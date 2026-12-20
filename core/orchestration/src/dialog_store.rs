//! Commands belong to one signed job. Only its original supervisor consumes
//! the FIFO, and it must commit "sending" before touching the provider.
use super::{Store, recovery, reservation};
use crate::{Request, Result, monotonic, now, sha256};
use rusqlite::{Connection, OptionalExtension, params};
use serde_json::{Value, json};

const MAX_COMMANDS: i64 = 32;
const IMAGE_LIMIT: usize = 16 << 20;

pub(super) fn migrate(tx: &Connection) -> Result<()> {
    tx.execute_batch(
        "CREATE TABLE dialogs (
            job TEXT PRIMARY KEY, request TEXT, scope TEXT, workspace TEXT, prior TEXT UNIQUE,
            session TEXT, root_digest TEXT UNIQUE, image_sha TEXT);
         CREATE TABLE dialog_images (job TEXT PRIMARY KEY, image BLOB NOT NULL);
         CREATE TABLE commands (
            job TEXT NOT NULL, seq INTEGER NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL,
            text TEXT NOT NULL, status TEXT NOT NULL, reply TEXT, preview TEXT, created INTEGER NOT NULL,
            updated INTEGER NOT NULL, sent INTEGER, ack INTEGER, PRIMARY KEY(job,id), UNIQUE(job,seq));
         PRAGMA user_version=3;",
    )?;
    Ok(())
}

fn valid_text(text: &str, limit: usize) -> bool {
    text.len() <= limit && !text.trim().is_empty() && !text.contains('\0')
}

fn workspace_digest() -> Result<String> {
    Ok(sha256(&serde_json::to_vec(
        &std::env::current_dir()?.canonicalize()?,
    )?))
}

fn valid_session(session: &str) -> bool {
    (5..=128).contains(&session.len())
        && session.as_bytes()[0].is_ascii_alphanumeric()
        && session
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"_-".contains(&c))
}

fn transition(kind: &str, old: &str, status: &str, first: bool, reply: Option<&str>) -> bool {
    if (status == "answered") != reply.is_some() || reply.is_some_and(|s| !valid_text(s, 64 << 10))
    {
        return false;
    }
    match (old, status) {
        ("queued", "sending" | "failed") => first,
        ("sending" | "accepted" | "delivered" | "streaming", "failed" | "uncertain") => true,
        ("sending", "answered") => kind == "close" && reply == Some("closed"),
        ("sending", "accepted")
        | ("accepted", "delivered")
        | ("delivered", "streaming")
        | ("delivered" | "streaming", "answered" | "interrupted") => kind != "close",
        _ => false,
    }
}

impl Store {
    // Only a cleanly stopped server produces a restorable image. Keep the
    // encrypted bytes separate from the frequently polled status snapshot.
    // The signed digest authenticates the exact image before it is opened.
    pub fn save_dialog_image(&self, path: &std::path::Path) -> Result<()> {
        let _pin = super::checked_handle(path, false)?;
        let db = Connection::open_with_flags(
            path,
            rusqlite::OpenFlags::SQLITE_OPEN_READ_WRITE | rusqlite::OpenFlags::SQLITE_OPEN_NOFOLLOW,
        )?;
        let busy: i64 = db.query_row("PRAGMA wal_checkpoint(TRUNCATE)", [], |row| row.get(0))?;
        if busy != 0 {
            return Err("provider database still busy".into());
        }
        drop(db);
        if std::fs::metadata(path)?.len() > IMAGE_LIMIT as u64 {
            return Err("provider session too large".into());
        }
        let source = std::fs::read(path)?;
        if source.len() > IMAGE_LIMIT {
            return Err("provider session too large".into());
        }
        let image = super::dpapi(&source, true)?;
        let digest = sha256(&image);
        self.update(|tx|{
            self.check_active(tx,true)?;
            if tx.execute("UPDATE dialogs SET image_sha=? WHERE job=? AND session IS NOT NULL AND image_sha IS NULL",
                          params![digest,self.job])?!=1{return Err("missing dialog image binding".into())}
            tx.execute("INSERT INTO dialog_images(job,image) VALUES(?,?)",params![self.job,image])?;
            Ok(())
        })
    }

    pub fn restore_dialog_image(&self, prior: &str, path: &std::path::Path) -> Result<()> {
        use std::io::Write;
        let tx = self.db.unchecked_transaction()?;
        self.check_active(&tx, true)?;
        Self::verify(&tx, &self.job)?;
        Self::verify(&tx, prior)?;
        let (digest,image):(String,Vec<u8>)=tx.query_row(
            "SELECT d.image_sha,i.image FROM dialogs d JOIN dialog_images i ON i.job=d.job
             JOIN dialogs child ON child.prior=d.job AND child.scope=d.scope AND child.session=d.session
             WHERE d.job=? AND child.job=? AND length(i.image)<=?",
            params![prior,self.job,IMAGE_LIMIT+4096],|row|Ok((row.get(0)?,row.get(1)?)))?;
        if sha256(&image) != digest {
            return Err("provider snapshot integrity check failed".into());
        }
        let bytes = super::dpapi(&image, false)?;
        if bytes.len() > IMAGE_LIMIT {
            return Err("provider session too large".into());
        }
        std::fs::File::create_new(path)?.write_all(&bytes)?;
        Ok(())
    }

    pub(super) fn dialog_reserve(
        &self,
        tx: &Connection,
        r: &Request,
        workspace: &std::path::Path,
    ) -> Result<()> {
        // Refuse to sign orphaned commands planted before this job was admitted.
        let orphan: bool = tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM dialogs WHERE job=?1)
             OR EXISTS(SELECT 1 FROM commands WHERE job=?1)",
            [&self.job],
            |row| row.get(0),
        )?;
        if orphan {
            return Err("unexpected dialog records".into());
        }
        if r.interactive
            && tx.execute(
                "INSERT INTO dialogs(job,request,workspace) VALUES(?,?,?)",
                params![
                    self.job,
                    sha256(&serde_json::to_vec(&(&r.prompt, &r.continue_from))?),
                    sha256(&serde_json::to_vec(workspace)?)
                ],
            )? != 1
        {
            return Err("dialog reservation lost".into());
        }
        Ok(())
    }

    fn check_active(&self, tx: &Connection, supervisor: bool) -> Result<()> {
        tx.query_row(
            "SELECT 1 FROM jobs WHERE job=? AND owner=? AND settled IS NULL AND cancelled=0
             AND state IN ('starting','running','blocked') AND deadline>? AND budget_tick>?
             AND (?=0 OR (supervisor_pid=? AND supervisor_created=?))",
            params![
                self.job,
                self.owner,
                now(),
                monotonic(),
                supervisor,
                std::process::id(),
                recovery::current_creation_time()?
            ],
            |_| Ok(()),
        )
        .optional()?
        .ok_or("dialog unavailable")?;
        Ok(())
    }

    pub fn dialog_begin(
        &self,
        scope: &str,
        prior: Option<&str>,
        prompt: &str,
    ) -> Result<Option<String>> {
        if !valid_text(prompt, 16 << 10) || scope.is_empty() {
            return Err("invalid dialog request".into());
        }
        let workspace = workspace_digest()?;
        self.update(|tx| {
            self.check_active(tx, true)?;
            reservation::verify_admission(tx)?;
            let request = sha256(&serde_json::to_vec(&(prompt, prior))?);
            let session = prior
                .map(|job| self.continue_dialog(tx, job, scope, &workspace))
                .transpose()?;
            // The unique prior survives payload deletion. The admission seal
            // binds that claim, so a deleted child cannot free the parent.
            if tx.execute(
                "UPDATE dialogs SET request=NULL,scope=?,prior=?,session=?
                 WHERE job=? AND workspace=? AND request=? AND scope IS NULL
                 AND EXISTS(SELECT 1 FROM jobs WHERE job=dialogs.job AND harness IN ('opencode','codex','cursor','claude') AND retry_of IS NULL)",
                params![scope, prior, session, self.job, workspace, request],
            )? != 1 {
                return Err("dialog request not reserved".into());
            }
            if prior.is_some() {
                reservation::seal_admission(tx)?;
            }
            self.enqueue(tx, &self.job, "prompt", prompt)?;
            Ok(session)
        })
    }

    fn continue_dialog(
        &self,
        tx: &Connection,
        prior: &str,
        scope: &str,
        workspace: &str,
    ) -> Result<String> {
        Self::verify(tx, prior)?;
        let session = tx.query_row(
            "SELECT d.session FROM dialogs d JOIN jobs j ON j.job=d.job
             JOIN jobs child ON child.job=?
             WHERE d.job=? AND j.owner=child.owner AND j.model=child.model
             AND j.harness=child.harness AND j.effort=child.effort AND d.scope=? AND d.workspace=?
             AND j.state IN ('finished','blocked') AND j.settled IS NOT NULL AND j.cancelled=0
             AND j.code=0 AND j.complete=1 AND j.truncated=0 AND j.reason IS NULL
             AND d.session=j.session AND NOT EXISTS(SELECT 1 FROM dialogs WHERE prior=d.job)
             AND EXISTS(SELECT 1 FROM commands WHERE job=d.job AND kind='close' AND status='answered')
             AND NOT EXISTS(SELECT 1 FROM commands WHERE job=d.job AND status NOT IN ('answered','interrupted')
                            AND NOT (kind='steer' AND status='failed' AND sent IS NULL))",
            params![self.job, prior, scope, workspace], |row| row.get::<_, String>(0),
        ).optional()?.filter(|s| valid_session(s)).ok_or("dialog continuation denied")?;
        Ok(session)
    }

    pub fn dialog_bind(&self, session: &str) -> Result<()> {
        if !valid_session(session) {
            return Err("invalid provider session".into());
        }
        self.update(|tx| {
            self.check_active(tx, true)?;
            reservation::verify_admission(tx)?;
            if tx.execute(
                "UPDATE dialogs SET session=?,root_digest=CASE WHEN prior IS NULL THEN ? END
                 WHERE job=? AND scope IS NOT NULL AND (session IS NULL OR session=?)",
                params![session, sha256(session.as_bytes()), self.job, session],
            )? != 1
            {
                return Err("missing dialog or session changed".into());
            }
            reservation::seal_admission(tx)
        })
    }

    fn enqueue(&self, tx: &Connection, id: &str, kind: &str, text: &str) -> Result<()> {
        let limit = MAX_COMMANDS - i64::from(kind != "close");
        let time = now();
        if tx.execute(
            "INSERT INTO commands(job,seq,id,kind,text,status,created,updated)
             SELECT job,(SELECT count(*)+1 FROM commands WHERE job=d.job),?,?,?,'queued',?,?
             FROM dialogs d WHERE job=?
             AND (SELECT count(*) FROM commands WHERE job=d.job)<?
             AND NOT EXISTS(SELECT 1 FROM commands WHERE job=d.job AND kind='close')",
            params![id, kind, text, time, time, self.job, limit],
        )? != 1
        {
            return Err("dialog missing, closing or full".into());
        }
        Ok(())
    }

    pub fn dialog_send(&self, id: &str, kind: &str, text: &str) -> Result<Value> {
        if id.len() != 32
            || id.bytes().all(|c| c == b'0')
            || !id
                .bytes()
                .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase())
            || !match kind {
                "close" => text.is_empty(),
                "steer" | "follow" => valid_text(text, 16 << 10),
                _ => false,
            }
        {
            return Err("invalid dialog command".into());
        }
        let workspace = workspace_digest()?;
        self.update(|tx| {
            tx.query_row(
                "SELECT 1 FROM dialogs WHERE job=? AND workspace=? AND scope IS NOT NULL",
                params![self.job, workspace],
                |_| Ok(()),
            )
            .optional()?
            .ok_or("dialog unavailable in this workspace")?;
            let existing = tx
                .query_row(
                    "SELECT status,kind=? AND text=? FROM commands WHERE job=? AND id=?",
                    params![kind, text, self.job, id],
                    |row| Ok((row.get::<_, String>(0)?, row.get::<_, bool>(1)?)),
                )
                .optional()?;
            let status = match existing {
                Some((status, true)) => status,
                Some((_, false)) => return Err("dialog command conflict".into()),
                None => {
                    self.check_active(tx, false)?;
                    self.enqueue(tx, id, kind, text)?;
                    "queued".into()
                }
            };
            Ok(json!({"job":self.job,"id":id,"kind":kind,"status":status}))
        })
    }

    pub fn dialog_next(&self) -> Result<Option<Value>> {
        let tx = self.db.unchecked_transaction()?;
        Self::verify(&tx, &self.job)?;
        self.check_active(&tx, true)?;
        Ok(tx.query_row(
            "SELECT id,kind,text FROM commands WHERE job=? AND status='queued' ORDER BY seq LIMIT 1",
            [&self.job],
            |row| Ok(json!({"id":row.get::<_, String>(0)?, "kind":row.get::<_, String>(1)?,
                            "text":row.get::<_, String>(2)?})),
        ).optional()?)
    }

    pub fn dialog_step(&self, id: &str, status: &str, reply: Option<&str>) -> Result<()> {
        self.update(|tx| {
            self.check_active(tx, true)?;
            let (kind, old, first): (String, String, bool) = tx.query_row(
                "SELECT kind,status,NOT EXISTS(
                    SELECT 1 FROM commands WHERE job=c.job AND status='queued' AND seq<c.seq
                 ) FROM commands c WHERE job=? AND id=?",
                params![self.job, id],
                |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)),
            )?;
            if !transition(&kind, &old, status, first, reply) {
                return Err("invalid dialog transition or reply".into());
            }
            if tx.execute(
                "UPDATE commands SET status=?1,reply=?2,updated=?3,
                 sent=CASE WHEN ?1='sending' THEN ?3 ELSE sent END,preview=NULL WHERE job=?4 AND id=?5",
                params![status, reply, now(), self.job, id],
            )? != 1
            {
                return Err("dialog command transition lost".into());
            }
            Ok(())
        })
    }

    pub fn dialog_preview(&self, id: &str, text: &str) -> Result<()> {
        self.update(|tx| {
            self.check_active(tx, true)?;
            if text.len() > 4096
                || tx.execute(
                    "UPDATE commands SET preview=? WHERE job=? AND id=? AND status='streaming'",
                    params![text, self.job, id],
                )? != 1
            {
                return Err("no streaming command".into());
            }
            Ok(())
        })
    }

    pub fn dialog_read(&self) -> Result<Value> {
        let tx = self.db.unchecked_transaction()?;
        Self::verify(&tx, &self.job)?;
        let session: Option<String> = tx.query_row(
            "SELECT d.session FROM dialogs d JOIN jobs j ON j.job=d.job
             WHERE j.job=? AND j.owner=? AND j.state!='removed'",
            params![self.job, self.owner],
            |row| row.get(0),
        )?;
        let commands = tx.prepare(
            "SELECT id,kind,status,reply,ack,created,updated,preview FROM commands WHERE job=? ORDER BY seq",
        )?.query_map([&self.job], |row| Ok(json!({
            "id":row.get::<_,String>(0)?, "kind":row.get::<_,String>(1)?,
            "status":row.get::<_,String>(2)?, "reply":row.get::<_,Option<String>>(3)?,
            "ack":row.get::<_,Option<i64>>(4)?, "created":row.get::<_,i64>(5)?,
            "updated":row.get::<_,i64>(6)?, "preview":row.get::<_,Option<String>>(7)?
        })))?.collect::<rusqlite::Result<Vec<_>>>()?;
        Ok(json!({"job":self.job,"session":session,"commands":commands}))
    }

    pub fn dialog_ack(&self, id: &str) -> Result<()> {
        self.update(|tx| {
            if tx.execute(
                "UPDATE commands SET ack=coalesce(ack,?) WHERE job=? AND id=?
                 AND status IN ('answered','interrupted','failed','uncertain')",
                params![now(), self.job, id],
            )? != 1
            {
                return Err("dialog reply unavailable".into());
            }
            Ok(())
        })
    }

    pub(super) fn dialog_stop(tx: &Connection, job: &str) -> Result<()> {
        tx.execute(
            "UPDATE commands SET status=CASE WHEN status='queued' THEN 'failed' ELSE 'uncertain' END,
             updated=?,preview=NULL WHERE job=? AND status IN ('queued','sending','accepted','delivered','streaming')",
            params![now(),job],
        )?;
        Ok(())
    }

    pub(super) fn dialog_remove(&self, tx: &Connection) -> Result<()> {
        let pending: bool = tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM commands WHERE job=? AND ack IS NULL)",
            [&self.job],
            |row| row.get(0),
        )?;
        if pending {
            return Err("unacknowledged dialog commands".into());
        }
        tx.execute("DELETE FROM commands WHERE job=?", [&self.job])?;
        tx.execute("DELETE FROM dialog_images WHERE job=?", [&self.job])?;
        tx.execute(
            "UPDATE dialogs SET session=NULL,scope=NULL,workspace=NULL,request=NULL,image_sha=NULL WHERE job=?",
            [&self.job],
        )?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Request, harness::Evidence};
    use std::path::Path;

    const JOB: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const SECOND: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    const CLOSE: &str = "cccccccccccccccccccccccccccccccc";
    const SESSION: &str = "ses_saved";

    fn reserve(
        dir: &Path,
        owner: &str,
        job: &str,
        interactive: bool,
        prior: Option<&str>,
    ) -> Result<Store> {
        let store = Store::open(dir, owner, job)?;
        let request: Request = serde_json::from_value(json!({
            "job":job, "harness":"opencode", "program":"test.exe",
            "model":"test/model", "effort":"high", "deadline_ms":now()+60_000,
            "prompt":"private prompt","interactive":interactive,"continue_from":prior
        }))?;
        assert!(store.reserve(&request)?);
        Ok(store)
    }

    fn started(dir: &Path) -> Result<Store> {
        let store = reserve(dir, "owner", JOB, true, None)?;
        assert_eq!(store.dialog_begin("scope", None, "private prompt")?, None);
        store.running()?;
        store.dialog_bind(SESSION)?;
        Ok(store)
    }

    fn deliver(store: &Store, id: &str) -> Result<()> {
        for status in ["sending", "accepted", "delivered", "streaming"] {
            store.dialog_step(id, status, None)?;
        }
        Ok(())
    }

    fn close(store: &mut Store) -> Result<()> {
        store.dialog_send(CLOSE, "close", "")?;
        store.dialog_step(CLOSE, "sending", None)?;
        store.dialog_step(CLOSE, "answered", Some("closed"))?;
        let ev = Evidence {
            session: Some(SESSION.into()),
            complete: true,
            text: "last reply".into(),
            ..Evidence::default()
        };
        store.record("finished", &ev, Some(0), true)?;
        Ok(())
    }

    #[test]
    fn fifo_replay_and_ack_do_not_replace_reply_snapshots() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = started(dir.path())?;
        let other = Store::open(dir.path(), "other", JOB)?;
        assert!(other.dialog_send(SECOND, "follow", "private").is_err());
        assert!(other.dialog_read().is_err());
        assert!(other.dialog_next().is_err());
        assert!(
            db.dialog_send(SECOND, "follow", &"a".repeat(16385))
                .is_err()
        );
        let send = || db.dialog_send(SECOND, "follow", "private");
        assert_eq!(send()?, send()?);
        assert!(db.dialog_send(SECOND, "steer", "private").is_err());
        assert!(db.dialog_send(SECOND, "follow", "changed").is_err());
        assert!(db.dialog_step(SECOND, "sending", None).is_err());
        assert_eq!(db.dialog_next()?.unwrap()["id"], JOB);
        deliver(&db, JOB)?;
        assert_eq!(db.dialog_next()?.unwrap()["id"], SECOND);
        assert!(db.dialog_ack(JOB).is_err());
        assert!(db.dialog_step(JOB, "answered", None).is_err());
        db.dialog_step(JOB, "answered", Some("first"))?;
        assert!(
            db.dialog_step(JOB, "answered", Some("replacement"))
                .is_err()
        );
        deliver(&db, SECOND)?;
        db.dialog_step(SECOND, "answered", Some("last reply"))?;
        assert_eq!(send()?["status"], "answered");
        assert!(db.dialog_next()?.is_none());
        close(&mut db)?;
        db.ack("finished")?;
        assert_eq!(db.pending()?[0]["job"], JOB);
        assert!(db.remove().is_err());
        db.dialog_ack(JOB)?;
        let history = db.dialog_read()?;
        assert_eq!(history["commands"][0]["reply"], "first");
        assert_eq!(history["commands"][1]["reply"], "last reply");
        assert!(!history.to_string().contains("private"));
        assert!(other.dialog_ack(SECOND).is_err());
        db.dialog_ack(JOB)?;
        assert_eq!(db.dialog_read()?, history);
        db.dialog_ack(SECOND)?;
        db.dialog_ack(CLOSE)?;
        db.remove()?;
        assert!(db.dialog_read().is_err());
        assert!(db.dialog_send(SECOND, "follow", "private").is_err());
        assert!(db.pending()?.as_array().unwrap().is_empty());
        Ok(())
    }

    #[test]
    fn continuation_claim_is_scoped_and_cannot_fork() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = started(dir.path())?;
        assert!(db.dialog_bind("ses_replaced").is_err());
        deliver(&db, JOB)?;
        db.dialog_step(JOB, "answered", Some("last reply"))?;
        let child = reserve(dir.path(), "owner", SECOND, true, Some(JOB))?;
        let resume = || child.dialog_begin("scope", Some(JOB), "private prompt");
        assert!(resume().is_err());
        close(&mut db)?;
        let foreign = reserve(dir.path(), "foreign", "foreign", true, Some(JOB))?;
        assert!(
            foreign
                .dialog_begin("scope", Some(JOB), "private prompt")
                .is_err()
        );
        assert!(
            child
                .dialog_begin("other", Some(JOB), "private prompt")
                .is_err()
        );
        assert!(child.dialog_begin("scope", Some(JOB), "changed").is_err());
        assert!(child.dialog_begin("scope", None, "private prompt").is_err());
        assert_eq!(resume()?.as_deref(), Some(SESSION));
        assert!(child.dialog_bind("ses_unrelated").is_err());
        child.dialog_bind(SESSION)?;
        let fork = reserve(dir.path(), "owner", "fork", true, Some(JOB))?;
        assert!(
            fork.dialog_begin("scope", Some(JOB), "private prompt")
                .is_err()
        );
        let fresh = reserve(dir.path(), "owner", "fresh", true, None)?;
        fresh.dialog_begin("scope", None, "private prompt")?;
        assert!(fresh.dialog_bind(SESSION).is_err());
        // Erasing another job's link must not free this session for a fork.
        db.db
            .execute("UPDATE dialogs SET prior=NULL WHERE job=?", [SECOND])?;
        assert!(
            fork.dialog_begin("scope", Some(JOB), "private prompt")
                .is_err()
        );
        db.db
            .execute("UPDATE dialogs SET prior=? WHERE job=?", [JOB, SECOND])?;
        db.db
            .execute("UPDATE dialogs SET root_digest=NULL WHERE job=?", [JOB])?;
        assert!(fresh.dialog_bind(SESSION).is_err());
        Ok(())
    }

    #[test]
    fn live_blocker_accepts_follow_up_and_rejected_steer_does_not_spend_session() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = started(dir.path())?;
        deliver(&db, JOB)?;
        db.dialog_step(JOB, "answered", Some("BLOCKED: clarify"))?;
        let blocker = Evidence {
            session: Some(SESSION.into()),
            text: "BLOCKED: clarify".into(),
            complete: true,
            ..Evidence::default()
        };
        db.record("blocked", &blocker, None, false)?;
        db.dialog_send(SECOND, "steer", "too late")?;
        db.dialog_step(SECOND, "failed", None)?;
        let follow = "dddddddddddddddddddddddddddddddd";
        db.dialog_send(follow, "follow", "clarification")?;
        deliver(&db, follow)?;
        db.dialog_step(follow, "answered", Some("last reply"))?;
        close(&mut db)?;
        assert_eq!(db.claim("blocked", "token")?["report"], blocker.text);
        let child = reserve(dir.path(), "owner", SECOND, true, Some(JOB))?;
        assert_eq!(
            child
                .dialog_begin("scope", Some(JOB), "private prompt")?
                .as_deref(),
            Some(SESSION)
        );
        Ok(())
    }

    #[test]
    fn recovery_preserves_uncertain_delivery_and_rejects_unsent_commands() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = started(dir.path())?;
        deliver(&db, JOB)?;
        db.dialog_send(SECOND, "steer", "change")?;
        db.dialog_send(CLOSE, "close", "")?;
        assert!(
            db.dialog_send("dddddddddddddddddddddddddddddddd", "follow", "late")
                .is_err()
        );
        db.dialog_step(SECOND, "sending", None)?;
        db.db.execute(
            "UPDATE jobs SET supervisor_created=supervisor_created-1",
            [],
        )?;
        Store::seal(&db.db, JOB)?;
        assert!(db.dialog_step(SECOND, "accepted", None).is_err());
        assert_eq!(db.recover()?["unknown"], json!([JOB]));
        let history = db.dialog_read()?;
        assert_eq!(history["commands"][0]["status"], "uncertain");
        assert_eq!(history["commands"][1]["status"], "uncertain");
        assert_eq!(history["commands"][2]["status"], "failed");
        assert!(db.dialog_next().is_err());
        assert_eq!(
            db.dialog_send(SECOND, "steer", "change")?["status"],
            "uncertain"
        );
        Ok(())
    }

    #[test]
    fn restore_requires_the_exact_protected_image() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = started(dir.path())?;
        deliver(&db, JOB)?;
        db.dialog_step(JOB, "answered", Some("last reply"))?;
        let path = dir.path().join("provider.sqlite");
        Connection::open(&path)?.execute_batch(
            "CREATE TABLE sample(value); INSERT INTO sample VALUES('private sentinel');",
        )?;
        db.save_dialog_image(&path)?;
        close(&mut db)?;
        let child = reserve(dir.path(), "owner", SECOND, true, Some(JOB))?;
        assert_eq!(
            child
                .dialog_begin("scope", Some(JOB), "private prompt")?
                .as_deref(),
            Some(SESSION)
        );
        let copy = dir.path().join("restored.sqlite");
        child.restore_dialog_image(JOB, &copy)?;
        assert_eq!(std::fs::read(&copy)?, std::fs::read(&path)?);
        assert!(child.restore_dialog_image(JOB, &copy).is_err());
        db.db
            .execute("UPDATE dialog_images SET image=zeroblob(length(image))", [])?;
        let invalid = dir.path().join("invalid.sqlite");
        assert!(child.restore_dialog_image(JOB, &invalid).is_err());
        assert!(!invalid.exists());
        Ok(())
    }

    #[test]
    fn signed_v2_jobs_survive_migration_without_authorizing_commands() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let db = reserve(dir.path(), "owner", JOB, false, None)?;
        db.db
            .execute_batch("DROP TABLE commands; DROP TABLE dialog_images; DROP TABLE dialogs; PRAGMA user_version=2;")?;
        drop(db);
        let db = Store::open(dir.path(), "owner", JOB)?;
        assert_eq!(db.receive()?["state"], "starting");
        assert!(db.dialog_send(SECOND, "steer", "inject").is_err());
        assert!(db.dialog_begin("scope", None, "private prompt").is_err());
        let db = reserve(dir.path(), "owner", SECOND, true, None)?;
        db.dialog_begin("scope", None, "private prompt")?;
        db.db.execute("UPDATE commands SET text='forged'", [])?;
        assert!(db.dialog_next().is_err());
        assert!(db.dialog_send(SECOND, "steer", "inject").is_err());
        assert!(db.receive().is_err());
        Ok(())
    }
}
