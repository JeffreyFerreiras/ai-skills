use super::Store;
use crate::{Result, now};
use rusqlite::{TransactionBehavior, params};
use serde_json::{Value, json};
use std::{
    io,
    os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle},
};
use windows_sys::Win32::{
    Foundation::{ERROR_INVALID_PARAMETER, FILETIME, HANDLE, WAIT_OBJECT_0, WAIT_TIMEOUT},
    System::Threading::{
        GetCurrentProcess, GetProcessTimes, OpenProcess, PROCESS_QUERY_LIMITED_INFORMATION,
        PROCESS_SYNCHRONIZE, WaitForSingleObject,
    },
};

fn creation_time(handle: HANDLE) -> io::Result<i64> {
    let empty = FILETIME {
        dwLowDateTime: 0,
        dwHighDateTime: 0,
    };
    let [mut created, mut exit, mut kernel, mut user] = [empty; 4];
    // SAFETY: the caller retains the process handle and each output is writable.
    if unsafe { GetProcessTimes(handle, &mut created, &mut exit, &mut kernel, &mut user) } == 0 {
        return Err(io::Error::last_os_error());
    }
    Ok((i64::from(created.dwHighDateTime) << 32) | i64::from(created.dwLowDateTime))
}

pub(super) fn current_creation_time() -> io::Result<i64> {
    // SAFETY: the current-process pseudo-handle is always valid and must not be closed.
    creation_time(unsafe { GetCurrentProcess() })
}

fn supervisor_gone(pid: u32, created: i64) -> io::Result<bool> {
    // SAFETY: query and wait only. Use the same owned handle for both identity and liveness.
    let raw = unsafe {
        OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SYNCHRONIZE,
            0,
            pid,
        )
    };
    if raw.is_null() {
        let err = io::Error::last_os_error();
        return if err.raw_os_error() == Some(ERROR_INVALID_PARAMETER as i32) {
            Ok(true)
        } else {
            Err(err)
        };
    }
    // SAFETY: OpenProcess returned a new, non-null handle.
    let handle = unsafe { OwnedHandle::from_raw_handle(raw) };
    if creation_time(handle.as_raw_handle())? != created {
        return Ok(true);
    }
    // SAFETY: handle is still owned here. Never wait for an active supervisor to finish.
    match unsafe { WaitForSingleObject(handle.as_raw_handle(), 0) } {
        WAIT_OBJECT_0 => Ok(true),
        WAIT_TIMEOUT => Ok(false),
        _ => Err(io::Error::last_os_error()),
    }
}

impl Store {
    pub fn recover(&mut self) -> Result<Value> {
        // A notifier can outlive settlement. Check both cases without holding a
        // database lock across OS probes, then compare the identity again on write.
        let snapshot = self.db.unchecked_transaction()?;
        super::reservation::verify_admission(&snapshot)?;
        let candidates = snapshot
            .prepare(
                "SELECT job,supervisor_pid,supervisor_created,
                 (settled IS NULL AND state!='unknown')
                 OR EXISTS(SELECT 1 FROM notices WHERE job=j.job AND delivery='sending')
                 FROM jobs j WHERE owner=? ORDER BY job",
            )?
            .query_map([&self.owner], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, Option<u32>>(1)?,
                    r.get::<_, Option<i64>>(2)?,
                    r.get::<_, bool>(3)?,
                ))
            })?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        let mut unknown = Vec::new();
        let mut uncertain = Vec::new();
        let mut unverified = Vec::new();
        let mut verified = Vec::new();
        for (job, pid, created, active) in candidates {
            if Self::verify(&snapshot, &job).is_err() {
                unverified.push(job);
            } else if active {
                verified.push((job, pid, created));
            }
        }
        snapshot.commit()?;
        for (job, pid, created) in verified {
            let (Some(pid), Some(created)) = (pid.filter(|p| *p > 0), created.filter(|c| *c > 0))
            else {
                unverified.push(job);
                continue;
            };
            match supervisor_gone(pid, created) {
                Ok(false) => continue,
                Err(_) => {
                    unverified.push(job);
                    continue;
                }
                Ok(true) => {}
            }
            let tx = self
                .db
                .transaction_with_behavior(TransactionBehavior::Immediate)?;
            Self::verify(&tx, &job)?;
            let identity = params![job, self.owner, pid, created];
            // Loss of the supervisor proves neither worker termination nor success.
            if tx.execute(
                "UPDATE jobs SET state='unknown',reason=COALESCE(reason,'supervisor lost; verify effects')
                 WHERE job=? AND owner=? AND supervisor_pid=? AND supervisor_created=?
                   AND settled IS NULL AND state!='unknown'",
                identity,
            )? == 1 {
                tx.execute(
                    "INSERT INTO notices(job,kind,created,delivery) VALUES(?,'unknown',?,'pending')
                     ON CONFLICT(job,kind) DO NOTHING",
                    params![job, now()],
                )?;
                Self::dialog_stop(&tx, &job)?;
                unknown.push(job.clone());
            }
            let kinds = tx
                .prepare(
                    "UPDATE notices SET delivery='uncertain' WHERE job=? AND delivery='sending'
                 AND EXISTS(SELECT 1 FROM jobs WHERE job=notices.job AND owner=?
                            AND supervisor_pid=? AND supervisor_created=?)
                 RETURNING kind",
                )?
                .query_map(identity, |r| r.get::<_, String>(0))?
                .collect::<rusqlite::Result<Vec<_>>>()?;
            Self::seal(&tx, &job)?;
            tx.commit()?;
            for kind in kinds {
                uncertain.push(json!({"job":job, "kind":kind}));
            }
        }
        Ok(json!({"unknown":unknown, "uncertain":uncertain, "unverified":unverified}))
    }
}
