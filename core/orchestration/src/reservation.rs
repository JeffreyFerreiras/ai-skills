use super::{Store, recovery};
use crate::{Request, Result, monotonic, now, sha256};
use rusqlite::{Connection, OptionalExtension, Transaction, TransactionBehavior, params};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    env, fs,
    path::{Component, Path, PathBuf},
};

fn admission_hash(db: &Connection) -> Result<String> {
    let mut data = Sha256::new();
    serde_json::to_writer(&mut data, &("admission-v1", db.path()))?;
    let mut stmt = db.prepare("SELECT job,settled,retry_of,owner FROM jobs ORDER BY job")?;
    let mut rows = stmt.query([])?;
    while let Some(row) = rows.next()? {
        serde_json::to_writer(
            &mut data,
            &(
                row.get::<_, String>(0)?,
                row.get::<_, Option<i64>>(1)?,
                row.get::<_, Option<String>>(2)?,
                row.get::<_, Option<String>>(3)?,
            ),
        )?;
    }
    let mut dialogs = db.prepare("SELECT job,prior,root_digest FROM dialogs ORDER BY job")?;
    let mut rows = dialogs.query([])?;
    while let Some(row) = rows.next()? {
        serde_json::to_writer(
            &mut data,
            &(
                "dialog",
                row.get::<_, String>(0)?,
                row.get::<_, Option<String>>(1)?,
                row.get::<_, Option<String>>(2)?,
            ),
        )?;
    }
    Ok(format!("{:x}", data.finalize()))
}

pub(super) fn seal_admission(db: &Connection) -> Result<()> {
    let proof = super::dpapi(admission_hash(db)?.as_bytes(), true)?;
    db.execute(
        "INSERT OR REPLACE INTO admission_seal(id,proof) VALUES(1,?)",
        [proof],
    )?;
    Ok(())
}

pub(super) fn verify_admission(db: &Connection) -> Result<()> {
    let proof: Vec<u8> = db.query_row("SELECT proof FROM admission_seal WHERE id=1", [], |r| {
        r.get(0)
    })?;
    if super::dpapi(&proof, false)? != admission_hash(db)?.as_bytes() {
        return Err("admission integrity check failed".into());
    }
    Ok(())
}

fn write_path(path: &Path, workspace: &Path) -> Result<PathBuf> {
    if !path.is_absolute()
        || path.components().any(|part| match part {
            Component::ParentDir => true,
            Component::Normal(name) => {
                let name = name.to_string_lossy();
                name.contains(':') || name.ends_with([' ', '.'])
            }
            _ => false,
        })
    {
        return Err("invalid write path".into());
    }
    let mut ancestor = path;
    while let Err(error) = fs::symlink_metadata(ancestor) {
        if error.kind() != std::io::ErrorKind::NotFound {
            return Err(error.into());
        }
        ancestor = ancestor.parent().ok_or("unresolved write path")?;
    }
    let mut resolved = ancestor.canonicalize()?;
    if resolved.is_file() {
        super::checked_handle(&resolved, false)?;
    }
    if ancestor != path {
        resolved.push(path.strip_prefix(ancestor)?);
    }
    if !resolved.starts_with(workspace) {
        return Err("write outside workspace".into());
    }
    Ok(PathBuf::from(
        resolved
            .to_str()
            .ok_or("invalid write path")?
            .to_uppercase(),
    ))
}

fn go(model: &str) -> bool {
    model
        .split_once('/')
        .is_some_and(|(provider, _)| provider.eq_ignore_ascii_case("opencode-go"))
}

fn check_capacity(db: &Connection, r: &Request, writes: &[PathBuf]) -> Result<()> {
    let mut active =
        db.prepare("SELECT job,model,concurrency,writes FROM jobs WHERE settled IS NULL")?;
    let mut rows = active.query([])?;
    let mut cap = r.concurrency;
    let mut count = 0;
    while let Some(row) = rows.next()? {
        Store::verify(db, &row.get::<_, String>(0)?)?;
        cap = cap.min(row.get(2)?);
        count += 1;
        if count >= cap {
            return Err("concurrency limit reached".into());
        }
        if go(&r.model) && go(&row.get::<_, String>(1)?) {
            return Err("included Go worker already active".into());
        }
        let held: Vec<PathBuf> = serde_json::from_str(&row.get::<_, String>(3)?)?;
        if writes.iter().any(|path| {
            held.iter()
                .any(|other| path.starts_with(other) || other.starts_with(path))
        }) {
            return Err("conflicting write claim".into());
        }
    }
    Ok(())
}

impl Store {
    fn retry_budget(
        &self,
        db: &Connection,
        prior: &str,
        scope: &str,
        deadline: i64,
    ) -> Result<i64> {
        Self::verify(db, prior)?;
        let tick = db
            .query_row(
                "SELECT budget_tick FROM jobs WHERE job=? AND owner=? AND retry_scope=?
             AND deadline=? AND state='failed' AND reason='provider unavailable'
             AND cancelled=0 AND settled IS NOT NULL
             AND NOT EXISTS (SELECT 1 FROM jobs WHERE retry_of=?)",
                params![prior, self.owner, scope, deadline, prior],
                |row| row.get::<_, i64>(0),
            )
            .optional()?
            .ok_or("retry not permitted")?;
        if !(1..=crate::contract::MAX_DEADLINE_MS).contains(&tick.saturating_sub(monotonic())) {
            return Err("retry budget expired or invalid".into());
        }
        Ok(tick)
    }

    pub fn reserve(&self, r: &Request) -> Result<bool> {
        let tick = monotonic();
        let remaining = r.deadline_ms.saturating_sub(now());
        if !(1..=r.job_class.limit()).contains(&remaining) {
            return Err("expired or invalid deadline".into());
        }
        if r.job != self.job || r.concurrency == 0 || r.retry_of.is_some() != r.no_effects {
            return Err("invalid reservation or no-effects decision".into());
        }
        let workspace = env::current_dir()?.canonicalize()?;
        let writes = r
            .writes
            .iter()
            .map(|path| write_path(path, &workspace))
            .collect::<Result<Vec<_>>>()?;
        let policy = env::var("ORCHESTRATOR_AUTH")
            .ok()
            .map(|s| serde_json::from_str::<Value>(&s))
            .transpose()?;
        let queue = env::var_os("ORCHESTRATOR_CODEX").map(PathBuf::from);
        let digest = sha256(&serde_json::to_vec(&(r, &workspace, policy, queue))?);
        let scope = sha256(&serde_json::to_vec(&(&r.prompt, &workspace, &writes))?);

        let tx = Transaction::new_unchecked(&self.db, TransactionBehavior::Immediate)?;
        verify_admission(&tx)?;
        let existing = tx
            .query_row(
                "SELECT owner=? AND digest=? AND state NOT IN ('unknown','removed')
             FROM jobs WHERE job=?",
                params![self.owner, digest, self.job],
                |row| row.get::<_, bool>(0),
            )
            .optional()?;
        if let Some(matches) = existing {
            if !matches {
                return Err("attempt conflict or unavailable".into());
            }
            Self::verify(&tx, &self.job)?;
            return Ok(false);
        }

        let mut budget = (tick + remaining).min(crate::contract::dispatch_limit());
        if let Some(prior) = &r.retry_of {
            budget = budget.min(self.retry_budget(&tx, prior, &scope, r.deadline_ms)?);
        }
        check_capacity(&tx, r, &writes)?;
        if now() >= r.deadline_ms || monotonic() >= budget {
            return Err("deadline expired during admission".into());
        }
        tx.execute(
            "INSERT INTO jobs(job,owner,harness,model,effort,deadline,state,created,
                supervisor_pid,supervisor_created,digest,writes,concurrency,retry_of,budget_tick,retry_scope)
             VALUES (?,?,?,?,?,?,'starting',?,?,?,?,?,?,?,?,?)",
            params![
                self.job, self.owner, serde_json::to_value(r.harness)?.as_str(),
                r.model, r.effort, r.deadline_ms, now(), std::process::id(),
                recovery::current_creation_time()?, digest, serde_json::to_string(&writes)?,
                r.concurrency, r.retry_of, budget, scope
            ],
        )?;
        self.dialog_reserve(&tx, r, &workspace)?;
        Self::seal(&tx, &self.job)?;
        seal_admission(&tx)?;
        tx.commit()?;
        Ok(true)
    }

    pub fn remaining_ms(&self) -> Result<i64> {
        let tx = self.db.unchecked_transaction()?;
        Self::verify(&tx, &self.job)?;
        let budget: i64 = tx.query_row(
            "SELECT budget_tick FROM jobs WHERE job=? AND owner=?",
            params![self.job, self.owner],
            |row| row.get(0),
        )?;
        Ok(budget.saturating_sub(monotonic()).max(0))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn go_matches_only_the_opencode_go_provider() {
        assert!(go("opencode-go/glm-5.4"));
        assert!(go("OpenCode-Go/glm-5.4"));
        assert!(!go("opencode/glm-5.4"));
        assert!(!go("opencode-go"));
        assert!(!go("/glm-5.4"));
        assert!(!go(""));
    }

    #[test]
    fn write_path_resolves_new_files_inside_the_workspace() {
        let workspace = tempfile::tempdir().unwrap();
        let root = workspace.path().canonicalize().unwrap();
        let resolved = write_path(&root.join("sub").join("out.txt"), &root).unwrap();
        assert!(resolved.to_string_lossy().eq_ignore_ascii_case(
            &root.join("sub").join("out.txt").to_string_lossy()
        ));
        assert!(resolved.is_absolute());
    }

    #[test]
    fn write_path_rejects_relative_parent_and_unclean_names() {
        let workspace = tempfile::tempdir().unwrap();
        let root = workspace.path().canonicalize().unwrap();
        assert!(write_path(Path::new("out.txt"), &root).is_err());
        assert!(write_path(&root.join("..").join("evil.txt"), &root).is_err());
        assert!(write_path(&root.join("name."), &root).is_err());
        assert!(write_path(&root.join("name "), &root).is_err());
        assert!(write_path(&root.join("a:b"), &root).is_err());
    }

    #[test]
    fn write_path_rejects_targets_outside_the_workspace() {
        let workspace = tempfile::tempdir().unwrap();
        let outside = tempfile::tempdir().unwrap();
        let root = workspace.path().canonicalize().unwrap();
        let target = outside.path().canonicalize().unwrap().join("out.txt");
        assert_eq!(
            write_path(&target, &root).unwrap_err().to_string(),
            "write outside workspace"
        );
    }
}
