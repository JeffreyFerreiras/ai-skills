//! Cursor Agent for Windows, based on the 2026.12.15-99da7c2 distribution.
//! Ask mode: https://cursor.com/changelog/cli-jan-16-2026
use super::*;
use std::path::{Path, PathBuf};

// The vendor shim runs the bundled node.exe with its sibling index.js.
// Check the package layout without executing a shell or selecting a version.
pub(super) fn bundled_script(program: &Path) -> Option<PathBuf> {
    let script = program.with_file_name("index.js");
    (program.file_name()?.eq_ignore_ascii_case("node.exe")
        && program.is_file()
        && script.is_file()
        && program.with_file_name("cursor-agent.ps1").is_file())
    .then_some(script)
}

pub(crate) fn cursor_prefix(req: &Request) -> Result<Vec<String>> {
    // Parameterized models can fall back to a default variant. The JSON
    // result doesn't attest the effective effort, so never promise a level.
    if req.effort != "default" {
        return Err("Cursor requires effort=default".into());
    }
    if req.model.eq_ignore_ascii_case("auto") || req.model.eq_ignore_ascii_case("default") {
        return Err("Cursor requires an explicit model ID".into());
    }
    let mut args = vec![];
    if let Some(script) = bundled_script(&req.program) {
        args.push(
            script
                .to_str()
                .ok_or("invalid Cursor package path")?
                .to_owned(),
        );
    } else if !req.program.file_name().is_some_and(|name| {
        name.eq_ignore_ascii_case("cursor-agent.exe") || name.eq_ignore_ascii_case("agent.exe")
    }) {
        return Err("expected Cursor Agent executable or its bundled node.exe".into());
    }
    Ok(args)
}

pub fn launch(req: &Request) -> Result<Launch> {
    let mut args = cursor_prefix(req)?;
    args.extend(
        [
            "--print",
            "--mode=ask",
            "--output-format",
            "json",
            "--disable-project-configs",
            "--exclude-workspace-context",
            "--disable-auto-update",
            "--model",
            &req.model,
        ]
        .into_iter()
        .map(String::from),
    );
    Ok(Launch {
        args,
        input: req.prompt.as_bytes().to_vec(),
        env: vec![],
    })
}

// JSON mode emits exactly one terminal result. Other output cannot establish
// completion, even if followed by a superficially successful result.
pub fn event(e: &mut Evidence, v: &Value) {
    if e.error.is_some() {
        return;
    }
    if e.complete || v["type"] != "result" || v["subtype"] != "success" || v["is_error"] != false {
        e.error = Some("unexpected or unsuccessful Cursor result");
        return;
    }
    e.session(&v["session_id"]);
    if e.error.is_some() {
        return;
    }
    let Some(text) = v["result"].as_str().filter(|s| !s.trim().is_empty()) else {
        e.error = Some("missing Cursor result text");
        return;
    };
    e.text = text.into();
    e.complete = true;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bundled_node_requires_the_cursor_package() {
        let dir = tempfile::tempdir().unwrap();
        let node = dir.path().join("node.exe");
        let script = dir.path().join("index.js");
        std::fs::write(&node, "").unwrap();
        std::fs::write(&script, "").unwrap();
        assert_eq!(bundled_script(&node), None);
        std::fs::write(dir.path().join("cursor-agent.ps1"), "").unwrap();
        assert_eq!(bundled_script(&node), Some(script));
    }

    #[test]
    fn requires_one_successful_result() {
        const SUCCESS: &[u8] = br#"{"type":"result","subtype":"success","is_error":false,"duration_ms":120,"duration_api_ms":120,"result":"finished","session_id":"s","request_id":"r"}"#;
        let mut e = Evidence::default();
        e.event(Harness::Cursor, SUCCESS);
        assert!(e.complete && e.error.is_none());
        assert_eq!(e.text, "finished");
        assert_eq!(e.session.as_deref(), Some("s"));
        e.event(Harness::Cursor, SUCCESS);
        assert!(e.error.is_some());

        for invalid in [
            r#"{"type":"error"}"#,
            r#"{"type":"result","subtype":"success","is_error":true,"session_id":"s","result":"no"}"#,
            r#"{"type":"result","subtype":"success","session_id":"s","result":"no"}"#,
            r#"{"type":"result","subtype":"success","is_error":false,"result":"no"}"#,
            r#"{"type":"result","subtype":"success","is_error":false,"session_id":"s","result":null}"#,
        ] {
            let mut e = Evidence::default();
            e.event(Harness::Cursor, invalid.as_bytes());
            e.event(Harness::Cursor, SUCCESS);
            assert!(e.error.is_some() && !e.complete, "{invalid}");
        }
    }
}
