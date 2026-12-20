use crate::{Result, now};
use rusqlite::hooks::{AuthAction, AuthContext, Authorization};
use rusqlite::{Connection, Transaction, TransactionBehavior, params, types::ValueRef};
use serde_json::{Value, json};
use std::{
    fs::{self, File, OpenOptions},
    io,
    os::windows::{fs::OpenOptionsExt, io::AsRawHandle},
    path::{Component, Path, Prefix},
    ptr::{null, null_mut},
    time::Duration,
};
use windows_sys::Win32::{
    Foundation::LocalFree,
    Security::Cryptography::{
        CRYPT_INTEGER_BLOB, CRYPTPROTECT_UI_FORBIDDEN, CryptProtectData, CryptUnprotectData,
    },
    Storage::FileSystem::{
        BY_HANDLE_FILE_INFORMATION, FILE_ATTRIBUTE_DIRECTORY, FILE_ATTRIBUTE_REPARSE_POINT,
        FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT, FILE_READ_DATA,
        FILE_SHARE_DELETE, FILE_SHARE_READ, FILE_SHARE_WRITE, GetFileInformationByHandle,
    },
};

#[path = "dialog_store.rs"]
mod dialog_store;
#[path = "recovery.rs"]
mod recovery;
#[path = "reservation.rs"]
mod reservation;

const DB_NAME: &str = "prototype.sqlite3";
const MAX_DB_BYTES: u64 = 256 << 20;
const CLAIM_MS: i64 = 30_000;

// Walk from the volume down without following redirects. Keep directory handles
// open without FILE_SHARE_DELETE so a checked ancestor cannot be swapped out.
fn checked_handle(path: &Path, directory: bool) -> io::Result<File> {
    open_handle(path, directory, true)
}

fn open_handle(path: &Path, directory: bool, pin: bool) -> io::Result<File> {
    let file = OpenOptions::new()
        .access_mode(if pin { FILE_READ_DATA } else { 0 })
        .share_mode(FILE_SHARE_READ | FILE_SHARE_WRITE | if pin { 0 } else { FILE_SHARE_DELETE })
        .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS)
        .open(path)?;
    let mut info = std::mem::MaybeUninit::<BY_HANDLE_FILE_INFORMATION>::uninit();
    // SAFETY: the open handle outlives the call. Windows initializes info on success.
    let info = unsafe {
        if GetFileInformationByHandle(file.as_raw_handle(), info.as_mut_ptr()) == 0 {
            return Err(io::Error::last_os_error());
        }
        info.assume_init()
    };
    if info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT != 0
        || (info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY != 0) != directory
        || (!directory && info.nNumberOfLinks != 1)
    {
        return Err(io::Error::other("unsafe journal path"));
    }
    Ok(file)
}

fn state_root(folder: &Path) -> Result<Vec<File>> {
    if folder.components().any(|p| p == Component::ParentDir) {
        return Err("invalid journal path".into());
    }
    let folder = std::path::absolute(folder)?;
    if !matches!(folder.components().next(), Some(Component::Prefix(p))
        if matches!(p.kind(), Prefix::Disk(_) | Prefix::VerbatimDisk(_)))
    {
        return Err("local state directory required".into());
    }
    let mut pins = Vec::new();
    let mut path = std::path::PathBuf::new();
    for part in folder.components() {
        path.push(part);
        if !matches!(part, Component::Normal(_)) {
            continue;
        }
        match fs::create_dir(&path) {
            Ok(()) => (),
            Err(err) if err.kind() == io::ErrorKind::AlreadyExists => (),
            Err(err) => return Err(err.into()),
        }
        pins.push(checked_handle(&path, true)?);
    }
    let db = path.join(DB_NAME);
    match OpenOptions::new()
        .write(true)
        .create_new(true)
        .share_mode(FILE_SHARE_READ | FILE_SHARE_WRITE)
        .open(&db)
    {
        Ok(file) => pins.push(file),
        Err(err) if err.kind() == io::ErrorKind::AlreadyExists => {
            pins.push(checked_handle(&db, false)?);
        }
        Err(err) => return Err(err.into()),
    }
    // Another writer must remain free to delete its transient rollback journal.
    for suffix in ["-journal", "-shm", "-wal"] {
        let sidecar = path.join(format!("{DB_NAME}{suffix}"));
        // Windows can report access denied while SQLite is deleting a
        // rollback journal. Recheck the path and its attributes, never skip it.
        for attempt in 0..=3 {
            match open_handle(&sidecar, false, false) {
                Ok(_) => break,
                Err(e) if e.kind() == io::ErrorKind::NotFound => break,
                Err(e) if attempt < 3 && matches!(e.raw_os_error(), Some(5 | 32)) => {
                    std::thread::sleep(Duration::from_millis(4))
                }
                Err(e) => return Err(e.into()),
            }
        }
    }
    Ok(pins)
}

// An untrusted trigger must not smuggle changes into a legitimate transaction
// between verification and sealing. Permit fault triggers that only abort.
fn authorize(context: AuthContext<'_>) -> Authorization {
    use AuthAction::{Delete, Insert, Update};
    match context.action {
        Delete { table_name } | Insert { table_name } | Update { table_name, .. }
            if context.accessor.is_some()
                && [
                    "jobs",
                    "notices",
                    "admission_seal",
                    "dialogs",
                    "commands",
                    "dialog_images",
                ]
                .iter()
                .any(|name| table_name.eq_ignore_ascii_case(name)) =>
        {
            Authorization::Deny
        }
        _ => Authorization::Allow,
    }
}

// DPAPI scopes the seal to this Windows account. This detects edits to the
// journal, not replacement by an attacker running arbitrary code as this user.
fn dpapi(bytes: &[u8], protect: bool) -> Result<Vec<u8>> {
    let input = CRYPT_INTEGER_BLOB {
        cbData: bytes.len().try_into()?,
        pbData: bytes.as_ptr().cast_mut(),
    };
    let mut output = CRYPT_INTEGER_BLOB {
        cbData: 0,
        pbData: null_mut(),
    };
    // SAFETY: DPAPI reads input for this call only. Its returned byte buffer
    // remains valid until freed with LocalFree. Neither branch permits UI.
    unsafe {
        let ok = if protect {
            CryptProtectData(
                &input,
                null(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut output,
            )
        } else {
            CryptUnprotectData(
                &input,
                null_mut(),
                null(),
                null(),
                null(),
                CRYPTPROTECT_UI_FORBIDDEN,
                &mut output,
            )
        };
        if ok == 0 || output.pbData.is_null() {
            return Err("journal seal unavailable".into());
        }
        let data = std::slice::from_raw_parts(output.pbData, output.cbData as usize).to_vec();
        LocalFree(output.pbData.cast());
        Ok(data)
    }
}

// Include column names, types, lengths and notice order. Fields added by a
// migration must be covered too. Never store a second plaintext report.
fn journal_hash(db: &Connection, job: &str) -> Result<String> {
    let mut data = db.path().ok_or("missing journal path")?.as_bytes().to_vec();
    data.push(0);
    for query in [
        "SELECT * FROM jobs WHERE job=?",
        "SELECT * FROM notices WHERE job=? ORDER BY rowid",
        // No rows means no additional hash input for existing v2 jobs.
        "SELECT * FROM dialogs WHERE job=?",
        "SELECT * FROM commands WHERE job=? ORDER BY seq",
    ] {
        let mut statement = db.prepare(query)?;
        let mut rows = statement.query([job])?;
        while let Some(row) = rows.next()? {
            for (i, name) in row.as_ref().column_names().into_iter().enumerate() {
                if name == "proof" {
                    continue;
                }
                data.extend_from_slice(name.as_bytes());
                data.push(0);
                match row.get_ref(i)? {
                    ValueRef::Null => data.push(0),
                    ValueRef::Integer(n) => {
                        data.push(1);
                        data.extend_from_slice(&n.to_le_bytes());
                    }
                    ValueRef::Text(s) => {
                        data.push(2);
                        data.extend_from_slice(&s.len().to_le_bytes());
                        data.extend_from_slice(s);
                    }
                    _ => return Err("invalid journal value".into()),
                }
            }
        }
    }
    Ok(crate::sha256(&data))
}

fn migrate(db: &mut Connection) -> Result<()> {
    let version = |db: &Connection| db.query_row("PRAGMA user_version", [], |r| r.get::<_, i64>(0));
    if version(db)? == 3 {
        return Ok(());
    }
    // Another opener may have upgraded the original unversioned schema while we waited.
    let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
    match version(&tx)? {
        0 => tx.execute_batch(
            "CREATE TABLE IF NOT EXISTS jobs (
                job TEXT PRIMARY KEY, owner TEXT, harness TEXT, model TEXT, effort TEXT,
                deadline INTEGER, state TEXT, cancelled INTEGER DEFAULT 0, created INTEGER,
                settled INTEGER, code INTEGER, session TEXT, report TEXT, reason TEXT);
             CREATE TABLE IF NOT EXISTS notices (
                job TEXT, kind TEXT, created INTEGER, delivery TEXT, ack INTEGER,
                PRIMARY KEY(job,kind));
             ALTER TABLE jobs ADD COLUMN supervisor_pid INTEGER;
             ALTER TABLE jobs ADD COLUMN supervisor_created INTEGER;
             ALTER TABLE notices ADD COLUMN queue_ms INTEGER;
             ALTER TABLE notices ADD COLUMN warning TEXT;
             PRAGMA user_version=1;",
        )?,
        1..=3 => {}
        _ => return Err("unsupported orchestration database version".into()),
    }
    let initialize_admission = version(&tx)? == 1;
    if initialize_admission {
        // Never bless a legacy record whose origin we cannot verify.
        tx.execute_batch(
            "ALTER TABLE jobs ADD COLUMN digest TEXT;
             ALTER TABLE jobs ADD COLUMN writes TEXT;
             ALTER TABLE jobs ADD COLUMN concurrency INTEGER;
             ALTER TABLE jobs ADD COLUMN retry_of TEXT;
             CREATE UNIQUE INDEX single_retry ON jobs(retry_of) WHERE retry_of IS NOT NULL;
             ALTER TABLE jobs ADD COLUMN budget_tick INTEGER;
             ALTER TABLE jobs ADD COLUMN retry_scope TEXT;
             ALTER TABLE jobs ADD COLUMN complete INTEGER;
             ALTER TABLE jobs ADD COLUMN truncated INTEGER;
             ALTER TABLE jobs ADD COLUMN proof BLOB;
             ALTER TABLE notices ADD COLUMN claim_token TEXT;
             ALTER TABLE notices ADD COLUMN claim_until INTEGER;
             ALTER TABLE notices ADD COLUMN snapshot TEXT;
             CREATE TABLE admission_seal(id INTEGER PRIMARY KEY, proof BLOB NOT NULL);
             PRAGMA user_version=2;",
        )?;
    }
    if version(&tx)? == 2 {
        dialog_store::migrate(&tx)?;
    }
    if initialize_admission {
        reservation::seal_admission(&tx)?;
    }
    tx.commit()?;
    Ok(())
}

pub struct Store {
    db: Connection,
    _pins: Vec<File>,
    owner: String,
    job: String,
}

impl Store {
    pub fn open(folder: &Path, owner: &str, job: &str) -> Result<Self> {
        let pins = state_root(folder)?;
        let mut db = Connection::open(folder.join(DB_NAME))?;
        db.authorizer(Some(authorize));
        db.busy_timeout(Duration::from_millis(200))?;
        db.execute_batch(
            "PRAGMA synchronous=FULL; PRAGMA secure_delete=ON; PRAGMA trusted_schema=OFF;",
        )?;
        let page_size: u64 = db.query_row("PRAGMA page_size", [], |r| r.get(0))?;
        let pages = MAX_DB_BYTES / page_size;
        let limit: u64 =
            db.query_row(&format!("PRAGMA max_page_count={pages}"), [], |r| r.get(0))?;
        if limit > pages {
            return Err("journal exceeds storage limit".into());
        }
        migrate(&mut db)?;
        Ok(Self {
            db,
            _pins: pins,
            owner: owner.into(),
            job: job.into(),
        })
    }
    fn verify(db: &Connection, job: &str) -> Result<()> {
        let proof: Option<Vec<u8>> =
            db.query_row("SELECT proof FROM jobs WHERE job=?", [job], |r| r.get(0))?;
        let proof = proof.ok_or("unverified legacy job")?;
        if dpapi(&proof, false)? != journal_hash(db, job)?.as_bytes() {
            return Err("journal integrity check failed".into());
        }
        Ok(())
    }
    fn seal(db: &Connection, job: &str) -> Result<()> {
        let proof = dpapi(journal_hash(db, job)?.as_bytes(), true)?;
        if db.execute("UPDATE jobs SET proof=? WHERE job=?", params![proof, job])? != 1 {
            return Err("lost journal entry".into());
        }
        Ok(())
    }
    fn update<T>(&self, change: impl FnOnce(&Connection) -> Result<T>) -> Result<T> {
        let tx = Transaction::new_unchecked(&self.db, TransactionBehavior::Immediate)?;
        Self::verify(&tx, &self.job)?;
        tx.query_row(
            "SELECT 1 FROM jobs WHERE job=? AND owner=?",
            params![self.job, self.owner],
            |_| Ok(()),
        )?;
        let result = change(&tx)?;
        Self::seal(&tx, &self.job)?;
        tx.commit()?;
        Ok(result)
    }
    pub fn running(&self) -> Result<()> {
        self.update(|tx| {
            if tx.execute(
                "UPDATE jobs SET state='running'
                 WHERE job=? AND state='starting' AND cancelled=0",
                [&self.job],
            )? != 1
            {
                return Err("job cannot start".into());
            }
            Ok(())
        })
    }
    pub fn cancelled(&self) -> Result<bool> {
        let tx = self.db.unchecked_transaction()?;
        Self::verify(&tx, &self.job)?;
        Ok(tx.query_row(
            "SELECT cancelled FROM jobs WHERE job=? AND owner=?",
            params![self.job, self.owner],
            |r| r.get(0),
        )?)
    }
    pub fn cancel(&self) -> Result<()> {
        self.update(|tx| {
            if tx.execute(
                "UPDATE jobs SET cancelled=1 WHERE job=?
                 AND (cancelled=1 OR (settled IS NULL AND state!='unknown'))",
                [&self.job],
            )? != 1
            {
                return Err("no active job in this thread".into());
            }
            Ok(())
        })
    }
    pub fn record(
        &mut self,
        state: &'static str,
        ev: &crate::harness::Evidence,
        code: Option<u32>,
        done: bool,
    ) -> Result<Option<&'static str>> {
        // A cancel committed before this transaction wins over a normal worker outcome.
        self.update(|tx| {
            let cancelled: bool = tx.query_row(
                "SELECT cancelled FROM jobs WHERE job=? AND settled IS NULL",
                [&self.job],
                |r| r.get(0),
            )?;
            if cancelled && !done {
                return Ok(None);
            }
            let state = if cancelled && matches!(state, "finished" | "failed" | "blocked") {
                "cancelled"
            } else {
                state
            };
            let t = now();
            let settled = (done && state != "unknown").then_some(t);
            if settled.is_some() {
                reservation::verify_admission(tx)?;
            }
            if tx.execute(
                "UPDATE jobs SET state=?,session=?,report=?,reason=?,code=?,settled=?,
                 complete=?,truncated=? WHERE job=? AND settled IS NULL AND state!='unknown'",
                params![
                    state,
                    ev.session,
                    ev.text,
                    ev.error,
                    code,
                    settled,
                    ev.complete,
                    ev.truncated,
                    self.job
                ],
            )? != 1
            {
                return Err("lost reservation".into());
            }
            if settled.is_some() {
                reservation::seal_admission(tx)?;
            }
            if done {
                Self::dialog_stop(tx, &self.job)?;
            }
            // A later result replaces the current report, but a delayed reader
            // claiming the live blocker must still see its original evidence.
            let snapshot = (!done).then(|| {
                json!({
                    "state":state,"report":ev.text,"session":ev.session,"reason":ev.error,
                    "complete":ev.complete,"truncated":ev.truncated,"code":code,"settled":null,
                    "cancelled":i64::from(cancelled)
                })
                .to_string()
            });
            let fresh = tx.execute(
                "INSERT OR IGNORE INTO notices(job,kind,created,delivery,snapshot)
                 VALUES(?,?,?,'pending',?)",
                params![self.job, state, t, snapshot],
            )? == 1;
            Ok(fresh.then_some(state))
        })
    }
    pub fn delivery(&self, kind: &str, state: &str) -> Result<bool> {
        if state != "sending" {
            return Err("expected a queue claim".into());
        }
        self.update(|tx| {
            Ok(tx.execute(
                "UPDATE notices SET delivery='sending',queue_ms=?
                 WHERE job=? AND kind=? AND delivery='pending' AND ack IS NULL
                 AND EXISTS(SELECT 1 FROM jobs WHERE job=notices.job
                            AND supervisor_pid=? AND supervisor_created=?)",
                params![
                    now(),
                    self.job,
                    kind,
                    std::process::id(),
                    recovery::current_creation_time()?
                ],
            )? == 1)
        })
    }
    pub fn finish_delivery(&self, kind: &str, state: &str, warning: Option<&str>) -> Result<()> {
        if !matches!(state, "accepted" | "uncertain" | "not-sent")
            || !matches!(
                warning,
                None | Some("resume_failed" | "diagnostic" | "queue_timeout" | "queue_error")
            )
        {
            return Err("invalid queue result".into());
        }
        // An acknowledgment may have arrived while the queue process was still running.
        self.update(|tx| {
            if tx.execute(
                "UPDATE notices SET delivery=?,warning=?
                 WHERE job=? AND kind=? AND delivery='sending'
                 AND EXISTS(SELECT 1 FROM jobs WHERE job=notices.job
                            AND supervisor_pid=? AND supervisor_created=?)",
                params![
                    state,
                    warning,
                    self.job,
                    kind,
                    std::process::id(),
                    recovery::current_creation_time()?
                ],
            )? != 1
            {
                return Err("lost queue claim".into());
            }
            Ok(())
        })
    }
    pub fn claim(&mut self, kind: &str, token: &str) -> Result<Value> {
        self.update(|tx| {
            let time = now();
            if tx.execute(
                "UPDATE notices SET claim_token=?,claim_until=? WHERE job=? AND kind=?
                 AND ack IS NULL AND (claim_token IS NULL OR claim_until<=? OR claim_token=?)",
                params![token, time + CLAIM_MS, self.job, kind, time, token],
            )? != 1
            {
                return Err("event unavailable or already claimed".into());
            }
            let mut report = self.report(tx)?;
            let snapshot: Option<String> = tx.query_row(
                "SELECT snapshot FROM notices WHERE job=? AND kind=?",
                params![self.job, kind],
                |r| r.get(0),
            )?;
            if let Some(snapshot) = snapshot {
                let fields: serde_json::Map<String, Value> = serde_json::from_str(&snapshot)?;
                for (name, value) in fields {
                    report[&name] = value;
                }
            }
            Ok(report)
        })
    }
    pub fn ack(&self, kind: &str) -> Result<()> {
        self.ack_claim(kind, None)
    }
    pub fn ack_claim(&self, kind: &str, token: Option<&str>) -> Result<()> {
        self.update(|tx| {
            let time = now();
            if tx.execute(
                "UPDATE notices SET ack=COALESCE(ack,?) WHERE job=? AND kind=?
                 AND claim_token IS ? AND (ack IS NOT NULL OR claim_until IS NULL OR claim_until>?)",
                params![time, self.job, kind, token, time],
            )? != 1 {
                return Err("unknown event or invalid claim".into());
            }
            Ok(())
        })
    }
    pub fn remove(&mut self) -> Result<()> {
        self.update(|tx| {
            let state: String = tx.query_row(
                "SELECT state FROM jobs WHERE job=? AND settled IS NOT NULL",
                [&self.job], |row| row.get(0)
            )?;
            if state == "removed" {
                return Ok(());
            }
            reservation::verify_admission(tx)?;
            if tx.execute(
                "UPDATE jobs SET state='removed',settled=?,harness=NULL,model=NULL,effort=NULL,
                 deadline=NULL,cancelled=NULL,created=NULL,code=NULL,session=NULL,report=NULL,
                 reason=NULL,supervisor_pid=NULL,supervisor_created=NULL,writes=NULL,concurrency=NULL,
                 budget_tick=NULL,retry_scope=NULL,complete=NULL,truncated=NULL
                 WHERE job=? AND state IN ('finished','blocked','failed','cancelled','timed-out')
                 AND EXISTS (SELECT 1 FROM notices WHERE job=jobs.job AND kind=jobs.state)
                 AND NOT EXISTS (SELECT 1 FROM notices WHERE job=jobs.job
                                 AND (ack IS NULL OR delivery IN ('uncertain','sending')))",
                params![now(), self.job],
            )? != 1 {
                return Err("job has unacknowledged or uncertain events".into());
            }
            tx.execute("DELETE FROM notices WHERE job=?", [&self.job])?;
            self.dialog_remove(tx)?;
            reservation::seal_admission(tx)?;
            Ok(())
        })
    }
    pub fn pending(&self) -> Result<Value> {
        let tx = self.db.unchecked_transaction()?;
        reservation::verify_admission(&tx)?;
        let mut st = tx.prepare(
            "SELECT j.job,j.state,j.deadline,j.settled,
             EXISTS (SELECT 1 FROM notices WHERE job=j.job AND ack IS NULL)
             OR EXISTS (SELECT 1 FROM commands WHERE job=j.job AND ack IS NULL),j.proof IS NULL
             FROM jobs j WHERE j.owner=? ORDER BY j.created,j.job",
        )?;
        let mut rows = st.query([&self.owner])?;
        let mut list = Vec::new();
        while let Some(row) = rows.next()? {
            let job: String = row.get(0)?;
            if row.get::<_, bool>(5)? {
                list.push(json!({"job":job, "state":"unverified"}));
                continue;
            }
            Self::verify(&tx, &job)?;
            let unsettled = row.get::<_, Option<i64>>(3)?.is_none();
            if unsettled || row.get::<_, bool>(4)? {
                list.push(json!({
                    "job": job,
                    "state": row.get::<_, String>(1)?,
                    "overdue": unsettled && row.get::<_, i64>(2)? <= now()
                }));
            }
        }
        Ok(json!(list))
    }
    pub fn receive(&self) -> Result<Value> {
        // Return the report and event log from the same snapshot, including during recovery.
        let tx = self.db.unchecked_transaction()?;
        Self::verify(&tx, &self.job)?;
        self.report(&tx)
    }
    fn report(&self, tx: &Connection) -> Result<Value> {
        let mut v = tx.query_row(
            "SELECT * FROM jobs WHERE job=? AND owner=? AND state!='removed'",
            params![self.job, self.owner],
            |row| {
                let mut v = json!({});
                for name in [
                    "job", "owner", "state", "harness", "model", "effort", "report", "session",
                    "reason",
                ] {
                    v[name] = json!(row.get::<_, Option<String>>(name)?);
                }
                for name in ["created", "deadline", "settled", "code", "cancelled"] {
                    v[name] = json!(row.get::<_, Option<i64>>(name)?);
                }
                for name in ["complete", "truncated"] {
                    v[name] = json!(row.get::<_, Option<bool>>(name)?.unwrap_or(false));
                }
                Ok(v)
            },
        )?;
        let mut st = tx.prepare(
            "SELECT kind,created,delivery,ack,queue_ms,warning,claim_until FROM notices WHERE job=? ORDER BY rowid",
        )?;
        v["events"] = Value::Array(
            st.query_map([&self.job], |r| {
                Ok(json!({
                    "kind": r.get::<_, String>(0)?,
                    "created": r.get::<_, i64>(1)?,
                    "delivery": r.get::<_, String>(2)?,
                    "ack": r.get::<_, Option<i64>>(3)?,
                    "queue_ms": r.get::<_, Option<i64>>(4)?,
                    "warning": r.get::<_, Option<String>>(5)?,
                    "claim_until": r.get::<_, Option<i64>>(6)?
                }))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?,
        );
        if v["settled"].is_null() && v["deadline"].as_i64().unwrap_or(0) <= now() {
            v["state"] = json!("unknown")
        }
        Ok(v)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Request;
    use crate::harness::{Evidence, Harness};

    #[test]
    fn legacy_jobs_survive_upgrade_without_inventing_ownership() -> Result<()> {
        let dir = tempfile::tempdir()?;
        Connection::open(dir.path().join("prototype.sqlite3"))?.execute_batch(
            "CREATE TABLE jobs (
                job TEXT PRIMARY KEY, owner TEXT, harness TEXT, model TEXT, effort TEXT,
                deadline INTEGER, state TEXT, cancelled INTEGER DEFAULT 0, created INTEGER,
                settled INTEGER, code INTEGER, session TEXT, report TEXT, reason TEXT);
             CREATE TABLE notices (
                job TEXT, kind TEXT, created INTEGER, delivery TEXT, ack INTEGER,
                PRIMARY KEY(job,kind));
             INSERT INTO jobs(job,owner,state,deadline,report)
                VALUES('old','thread','blocked',42,'partial');
             INSERT INTO notices VALUES('old','blocked',23,'sending',NULL);",
        )?;
        let mut db = Store::open(dir.path(), "thread", "old")?;
        assert_eq!(
            db.recover()?,
            json!({"unknown":[],"uncertain":[],"unverified":["old"]})
        );
        assert!(db.receive().is_err());
        assert!(db.remove().is_err());
        assert_eq!(db.pending()?, json!([{"job":"old","state":"unverified"}]));
        assert_eq!(
            db.db
                .query_row("SELECT report FROM jobs WHERE job='old'", [], |r| r
                    .get::<_, String>(0))?,
            "partial"
        );
        Ok(())
    }

    fn reserved(path: &Path) -> Result<Store> {
        let db = Store::open(path, "thread", "job")?;
        db.reserve(&Request {
            job: "job".into(),
            job_class: Default::default(),
            harness: Harness::Codex,
            program: "test.exe".into(),
            model: "test".into(),
            effort: "high".into(),
            deadline_ms: now() + 60_000,
            prompt: "test".into(),
            notify: false,
            interactive: false,
            continue_from: None,
            concurrency: 4,
            writes: vec![],
            retry_of: None,
            no_effects: false,
        })?;
        Ok(db)
    }

    #[test]
    fn expired_claim_can_be_replaced_without_losing_blocker_evidence() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = reserved(dir.path())?;
        let mut evidence = Evidence {
            text: "BLOCKED: which box?".into(),
            ..Evidence::default()
        };
        db.record("blocked", &evidence, None, false)?;
        let original = db.claim("blocked", "first")?;
        assert!(!original.to_string().contains("first"));
        assert!(db.claim("blocked", "second").is_err());
        assert!(db.ack("blocked").is_err());
        db.db.execute("UPDATE notices SET claim_until=0", [])?;
        Store::seal(&db.db, "job")?;
        assert!(db.ack_claim("blocked", Some("first")).is_err());
        evidence.text = "answer".into();
        evidence.complete = true;
        db.record("finished", &evidence, Some(0), true)?;
        let delayed = db.claim("blocked", "second")?;
        assert_eq!(delayed["report"], original["report"]);
        assert_eq!(delayed["state"], "blocked");
        assert!(delayed["settled"].is_null());
        assert_eq!(db.receive()?["report"], "answer");
        db.ack("finished")?;
        assert!(db.remove().is_err());
        assert!(db.ack_claim("blocked", Some("first")).is_err());
        db.ack_claim("blocked", Some("second"))?;
        db.ack_claim("blocked", Some("second"))?;
        db.remove()?;
        db.remove()?;
        assert!(db.receive().is_err());
        assert_eq!(db.pending()?, json!([]));
        Ok(())
    }

    #[test]
    fn injected_trigger_cannot_redirect_a_verified_update() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let db = reserved(dir.path())?;
        Connection::open(dir.path().join(DB_NAME))?.execute_batch(
            "CREATE TRIGGER redirect AFTER UPDATE OF cancelled ON jobs
             BEGIN UPDATE jobs SET owner='stranger'; END;",
        )?;
        assert!(db.cancel().is_err());
        let unchanged = db.receive()?;
        assert_eq!(unchanged["owner"], "thread");
        assert_eq!(unchanged["cancelled"], 0);
        Ok(())
    }

    #[test]
    fn changed_notice_cannot_authorize_cleanup_or_be_resealed() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = reserved(dir.path())?;
        db.record("finished", &Evidence::default(), Some(0), true)?;
        db.db.execute("UPDATE notices SET ack=42", [])?;
        assert!(db.receive().is_err());
        assert!(db.ack("finished").is_err());
        assert!(db.remove().is_err());
        assert!(db.pending().is_err());
        assert_eq!(db.recover()?["unverified"], json!(["job"]));
        Ok(())
    }

    #[test]
    fn copied_database_is_bound_to_its_original_location() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let other = tempfile::tempdir()?;
        drop(reserved(dir.path())?);
        fs::copy(dir.path().join(DB_NAME), other.path().join(DB_NAME))?;
        let db = Store::open(other.path(), "thread", "job")?;
        assert!(db.receive().is_err());
        assert!(db.cancel().is_err());
        Ok(())
    }

    #[test]
    fn reused_pid_is_not_a_live_supervisor() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = reserved(dir.path())?;
        assert_eq!(db.recover()?["unknown"], json!([]));
        db.db.execute(
            "UPDATE jobs SET supervisor_created=supervisor_created-1",
            [],
        )?;
        assert_eq!(db.recover()?["unverified"], json!(["job"]));
        Store::seal(&db.db, "job")?;
        assert_eq!(db.recover()?["unknown"], json!(["job"]));
        assert_eq!(db.recover()?["unknown"], json!([]));
        assert!(db.receive()?["settled"].is_null());
        assert!(db.running().is_err());
        Ok(())
    }

    #[test]
    fn unknown_keeps_the_reservation_even_after_ack() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = reserved(dir.path())?;
        db.cancel()?;
        assert_eq!(
            db.record("unknown", &Evidence::default(), None, true)?,
            Some("unknown")
        );
        db.ack("unknown")?;
        assert!(db.receive()?["settled"].is_null());
        assert_eq!(db.pending()?[0]["state"], "unknown");
        assert!(
            db.record("finished", &Evidence::default(), Some(0), true)
                .is_err()
        );
        Ok(())
    }

    #[test]
    fn committed_cancel_and_ack_win_races() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let mut db = reserved(dir.path())?;
        let caller = Store::open(dir.path(), "thread", "job")?;
        let evidence = Evidence::default();
        db.running()?;
        db.record("blocked", &evidence, None, false)?;
        caller.ack("blocked")?;
        assert!(!db.delivery("blocked", "sending")?);
        caller.cancel()?;
        caller.cancel()?;
        assert_eq!(
            db.record("finished", &evidence, Some(0), true)?,
            Some("cancelled")
        );
        assert!(db.delivery("cancelled", "sending")?);
        caller.cancel()?;
        assert!(!db.delivery("cancelled", "sending")?);
        caller.ack("cancelled")?;
        let ack = caller.receive()?["events"][1]["ack"].clone();
        assert!(ack.is_number());
        db.finish_delivery("cancelled", "accepted", Some("resume_failed"))?;
        caller.ack("cancelled")?;
        let job = caller.receive()?;
        assert_eq!(job["state"], "cancelled");
        let event = &job["events"][1];
        assert_eq!(event["ack"], ack);
        assert_eq!(event["delivery"], "accepted");
        assert_eq!(event["warning"], "resume_failed");
        assert!(event["queue_ms"].is_number());
        assert_eq!(caller.pending()?, json!([]));
        Ok(())
    }
}
