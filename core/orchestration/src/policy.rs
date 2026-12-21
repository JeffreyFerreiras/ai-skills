use crate::{Request, Result, harness::Harness, sha256, valid_id};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    env,
    fs::{self, File, OpenOptions},
    io::{self, BufReader},
    os::windows::fs::{MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
};
use windows_sys::Win32::Storage::FileSystem::{FILE_ATTRIBUTE_REPARSE_POINT, FILE_SHARE_READ};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Approval {
    protocol: u32,
    #[serde(default)]
    job_class: crate::contract::JobClass,
    job: String,
    thread: String,
    workspace: PathBuf,
    program: PathBuf,
    sha256: String,
    codex_sha256: Option<String>,
    cursor_script_sha256: Option<String>,
    model: String,
    effort: String,
    harness: Harness,
    prompt_sha256: String,
    deadline_ms: i64,
    permissions: String,
    billing: String,
    concurrency: u32,
    writes: Vec<PathBuf>,
    retry_of: Option<String>,
    no_effects: bool,
    #[serde(default)]
    interactive: bool,
    #[serde(default)]
    continue_from: Option<String>,
}

fn approval() -> Result<Approval> {
    let raw = env::var("ORCHESTRATOR_AUTH")
        .map_err(|_| "authorization_required: missing lead approval")?;
    serde_json::from_str(&raw).map_err(|_| "invalid_authorization: malformed lead approval".into())
}

pub fn local(path: &Path) -> bool {
    use std::path::{Component, Prefix};
    path.is_absolute()
        && matches!(path.components().next(),Some(Component::Prefix(prefix)) if matches!(prefix.kind(),Prefix::Disk(_)|Prefix::VerbatimDisk(_)))
        && !path.components().any(|part| {
            matches!(part, Component::ParentDir)
                || matches!(part,Component::Normal(n) if n.to_string_lossy().contains(':'))
        })
}

fn pin(path: &Path, digest: &str) -> Result<File> {
    if !local(path)
        || !path.is_file()
        || path.ancestors().any(|p| {
            fs::symlink_metadata(p).map_or(true, |m| {
                m.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0
            })
        })
    {
        return Err("unsafe_image: expected a local regular image without reparse points".into());
    }
    let file = OpenOptions::new()
        .read(true)
        .share_mode(FILE_SHARE_READ)
        .open(path)
        .map_err(|_| "image_busy: cannot lock approved image")?;
    let mut hash = Sha256::new();
    io::copy(&mut BufReader::new(&file), &mut hash)?;
    if digest != format!("{:x}", hash.finalize()) {
        return Err("image_changed: executable digest mismatch".into());
    }
    Ok(file)
}

pub fn pin_cli(path: &Path) -> Result<File> {
    pin(
        path,
        &approval()?
            .codex_sha256
            .ok_or("queue_not_approved: missing trusted Codex digest")?,
    )
}

pub fn authorize(req: &Request, owner: &str, cli: Option<&Path>) -> Result<Vec<File>> {
    let a = approval()?;
    if a.protocol != 1 {
        return Err("invalid_protocol: expected protocol 1".into());
    }
    if a.thread != owner {
        return Err("thread_mismatch: wrong thread".into());
    }
    if !local(&a.workspace)
        || !a.workspace.is_dir()
        || a.workspace.canonicalize()? != env::current_dir()?.canonicalize()?
    {
        return Err("workspace_mismatch: unapproved working directory".into());
    }
    if req.interactive != a.interactive
        || a.continue_from != req.continue_from
        || (!req.interactive && req.continue_from.is_some())
        || req.continue_from.as_deref().is_some_and(|id| {
            !valid_id(id) || id == req.job || id == "00000000000000000000000000000000"
        })
        || (req.interactive
            && (req.retry_of.is_some()
                || (req.harness == Harness::Opencode
                    && (!req.model.starts_with("opencode-go/") || req.model == "opencode-go/"))
                || req.prompt.len() > 16 * 1024))
    {
        return Err("dialog_denied: unsupported or unauthorized interactive mode".into());
    }
    if a.job != req.job
        || a.job_class != req.job_class
        || a.program != req.program
        || a.model != req.model
        || a.effort != req.effort
        || a.harness != req.harness
        || a.prompt_sha256 != sha256(req.prompt.as_bytes())
        || a.deadline_ms != req.deadline_ms
        || a.codex_sha256.is_some() != req.notify
    {
        return Err("request_mismatch: request differs from lead authorization".into());
    }
    if a.permissions != "restricted"
        || a.writes != req.writes
        || a.concurrency != req.concurrency
        || !(1..=64).contains(&req.concurrency)
        || req.writes.len() > 64
        || req.writes.iter().any(|p| !local(p))
    {
        return Err("permission_denied: invalid permissions or scheduling claims".into());
    }
    if a.retry_of != req.retry_of
        || a.no_effects != req.no_effects
        || req.retry_of.is_some() != req.no_effects
        || req
            .retry_of
            .as_deref()
            .is_some_and(|s| !valid_id(s) || s == req.job)
    {
        return Err("retry_denied: missing linked no-effects approval".into());
    }
    let go = req.model.to_ascii_lowercase().starts_with("opencode-go/");
    if a.billing != if go { "included" } else { "approved" }
        || (go && (req.harness != Harness::Opencode || !req.model.starts_with("opencode-go/")))
    {
        return Err("billing_unverified: unsupported billing approval".into());
    }
    let mut pins = vec![pin(&req.program, &a.sha256)?];
    if req.harness == Harness::Cursor
        && req
            .program
            .file_name()
            .is_some_and(|x| x.eq_ignore_ascii_case("node.exe"))
    {
        pins.push(pin(
            &req.program.with_file_name("index.js"),
            a.cursor_script_sha256
                .as_deref()
                .ok_or("image_changed: missing Cursor script digest")?,
        )?);
    }
    if let Some(path) = cli {
        pin_cli(path)?;
    }
    Ok(pins)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Control {
    thread: String,
    job: String,
    id: String,
    kind: String,
    workspace: PathBuf,
    text_sha256: String,
}

pub fn control(owner: &str, job: &str, id: &str, kind: &str, text: &str) -> Result<()> {
    let raw = env::var("ORCHESTRATOR_CONTROL").map_err(|_| "missing lead control approval")?;
    let c: Control = serde_json::from_str(&raw).map_err(|_| "invalid lead control approval")?;
    if c.thread != owner
        || c.job != job
        || c.id != id
        || c.kind != kind
        || c.text_sha256 != sha256(text.as_bytes())
        || !local(&c.workspace)
        || c.workspace.canonicalize()? != env::current_dir()?.canonicalize()?
    {
        return Err("control differs from lead approval".into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn local_accepts_absolute_disk_paths() {
        assert!(local(Path::new(r"C:\work\repo")));
        assert!(local(Path::new(r"C:\work\repo\file.txt")));
        assert!(local(Path::new(r"D:\a\b\c")));
    }

    #[test]
    fn local_rejects_relative_unc_parent_and_colon_paths() {
        assert!(!local(Path::new(r"work\repo")));
        assert!(!local(Path::new(r"\\server\share\repo")));
        assert!(!local(Path::new(r"\\?\UNC\server\share")));
        assert!(!local(Path::new(r"C:\work\..\repo")));
        assert!(!local(Path::new(r"C:\work\a:b")));
        assert!(!local(Path::new("")));
    }
}
