mod claude;
mod codex;
mod cursor;
mod opencode;
pub(crate) use cursor::cursor_prefix;

use crate::{Request, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;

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

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn blocked_requires_blocker_text_without_an_error() {
        let mut e = Evidence::default();
        e.text = "  BLOCKED: need input".into();
        assert!(e.blocked());
        e.error = Some("provider error");
        assert!(!e.blocked());
        e.error = None;
        e.text = "answer".into();
        assert!(!e.blocked());
    }

    #[test]
    fn session_accepts_one_nonempty_bounded_identity() {
        let mut e = Evidence::default();
        e.session(&json!("ses_1"));
        assert_eq!(e.session.as_deref(), Some("ses_1"));
        e.session(&json!("ses_1"));
        assert!(e.error.is_none());
        e.session(&json!("ses_2"));
        assert_eq!(e.error, Some("session changed"));
        assert_eq!(e.session.as_deref(), Some("ses_1"));

        for bad in [json!(""), json!("   "), json!(1), json!("x".repeat(161))] {
            let mut fresh = Evidence::default();
            fresh.session(&bad);
            assert_eq!(fresh.error, Some("missing session"), "{bad}");
            assert!(fresh.session.is_none());
        }
    }

    #[test]
    fn event_rejects_malformed_missing_type_and_non_assistant_roles() {
        let mut bad_json = Evidence::default();
        bad_json.event(Harness::Codex, b"not json");
        assert_eq!(bad_json.error, Some("invalid JSON"));
        assert!(!bad_json.complete);

        let mut no_type = Evidence::default();
        no_type.event(Harness::Codex, br#"{"session":"s"}"#);
        assert_eq!(no_type.error, Some("missing event type"));

        let mut role = Evidence::default();
        role.event(
            Harness::Codex,
            br#"{"type":"thread.started","thread_id":"t","message":{"role":"user"}}"#,
        );
        assert_eq!(role.error, Some("unexpected response role"));
    }

    #[test]
    fn event_after_completion_fails_and_first_error_is_kept() {
        let mut e = Evidence::default();
        e.complete = true;
        e.text = "answer".into();
        e.event(Harness::Codex, br#"{"type":"turn.started"}"#);
        assert_eq!(e.error, Some("event after completion"));
        assert!(!e.complete);

        let mut kept = Evidence {
            error: Some("first"),
            ..Evidence::default()
        };
        kept.event(Harness::Codex, b"not json");
        assert_eq!(kept.error, Some("first"));
    }

    #[test]
    fn event_flags_embedded_provider_errors() {
        let mut e = Evidence::default();
        e.event(Harness::Codex, br#"{"type":"thread.started","thread_id":"t","error":{"code":1}}"#);
        assert_eq!(e.error, Some("provider error"));
    }
}
