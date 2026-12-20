//! Adapters own the external CLI grammar and translate only recognized events.
mod claude;
mod codex;
mod cursor;
mod opencode;
pub(crate) use cursor::cursor_prefix;

use crate::{Request, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;

/// Inventory only. Discovery never selects or executes an untrusted PATH entry.
pub fn probe() -> Value {
    let dirs = std::env::var_os("PATH").unwrap_or_default();
    let find = |names: &[&str]| {
        let mut seen = std::collections::HashSet::new();
        std::env::split_paths(&dirs)
            .filter(|p| p.is_absolute())
            .flat_map(|dir| names.iter().map(move |name| dir.join(name)))
            .filter(|path| seen.insert(path.to_string_lossy().to_ascii_lowercase()))
            .filter(|path| path.is_file())
            .collect::<Vec<_>>()
    };
    let mut cursor_nodes = std::env::var_os("LOCALAPPDATA")
        .map(|p| std::path::PathBuf::from(p).join("cursor-agent/versions"))
        .and_then(|p| p.read_dir().ok())
        .into_iter()
        .flatten()
        .filter_map(|entry| entry.ok())
        .map(|entry| entry.path().join("node.exe"))
        .filter(|path| cursor::bundled_script(path).is_some())
        .collect::<Vec<_>>();
    cursor_nodes.sort();
    let mut claude = find(&[
        "claude.exe",
        "node_modules/@anthropic-ai/claude-code-win32-x64/claude.exe",
    ]);
    if let Some(home) = std::env::var_os("USERPROFILE") {
        let native = std::path::PathBuf::from(home).join(".local/bin/claude.exe");
        if native.is_file() && !claude.contains(&native) {
            claude.push(native);
        }
    }
    serde_json::json!({
        "opencode": {"adapter":"json","dialog":"v2-session", "candidates":find(&["opencode.exe","node_modules/@opencode/cli/bin/opencode.exe"])},
        "codex": {"adapter":"exec-json","dialog":"app-server", "candidates":find(&["codex.exe","node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe"])},
        "claude": {"adapter":"print-stream-json","dialog":"stream-json", "candidates":claude},
        "cursor": {"adapter":"headless-json","dialog":"acp","headless_candidates":find(&["cursor-agent.exe","agent.exe"]),
          "bundled_nodes":cursor_nodes,
          "editor_launchers":find(&["cursor.cmd","cursor.exe","grok-build.cmd"])}
    })
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum Harness {
    Opencode,
    Codex,
    Cursor,
    Claude,
}

pub struct Launch {
    pub args: Vec<String>,
    pub input: Vec<u8>,
    pub env: Vec<(String, String)>,
}

#[derive(Default, Debug)]
pub struct Evidence {
    pub expected: Option<(String, String)>,
    pub session: Option<String>,
    pub text: String,
    pub complete: bool,
    pub truncated: bool,
    pub error: Option<&'static str>,
    pub(super) step_open: bool,
    pub(super) message: Option<String>,
}
impl Evidence {
    fn session(&mut self, value: &Value) {
        if let Some(id) = value
            .as_str()
            .filter(|s| !s.trim().is_empty() && s.len() <= 160)
        {
            if self.session.as_deref().is_some_and(|old| old != id) {
                self.error = Some("session changed");
            } else {
                self.session = Some(id.into())
            }
        } else {
            self.error = Some("missing session")
        }
    }
    pub fn blocked(&self) -> bool {
        self.error.is_none() && self.text.trim_start().starts_with("BLOCKED:")
    }
    pub fn event(&mut self, kind: Harness, bytes: &[u8]) {
        // A later success cannot repair invalid evidence. Keep the first reason
        // and any subsequent usable output, but never announce it as a blocker.
        let prior_error = self.error;
        self.parse(kind, bytes);
        self.error = prior_error.or(self.error);
        if self.error.is_some() {
            self.complete = false;
        }
    }
    fn parse(&mut self, kind: Harness, bytes: &[u8]) {
        let Ok(v) = serde_json::from_slice::<Value>(bytes) else {
            self.error = Some("invalid JSON");
            return;
        };
        if !v["type"].is_string() {
            self.error = Some("missing event type");
            return;
        }
        if self.complete
            && !(kind == Harness::Opencode && v["type"] == "step_start" && self.blocked())
        {
            self.error = Some("event after completion");
            return;
        }
        if [&v, &v["message"], &v["part"], &v["item"]]
            .iter()
            .any(|node| node.get("role").is_some_and(|role| role != "assistant"))
        {
            self.error = Some("unexpected response role");
            return;
        }
        if v["type"] != "error" && (!v["error"].is_null() || v["is_error"] == true) {
            self.error = Some("provider error");
            return;
        }
        match kind {
            Harness::Opencode => opencode::event(self, &v),
            Harness::Codex => codex::event(self, &v),
            Harness::Cursor => cursor::event(self, &v),
            Harness::Claude => claude::event(self, &v),
        }
    }
}

pub fn launch(req: &Request) -> Result<Launch> {
    match req.harness {
        Harness::Opencode => opencode::launch(req),
        Harness::Codex => codex::launch(req),
        Harness::Cursor => cursor::launch(req),
        Harness::Claude => claude::launch(req),
    }
}
