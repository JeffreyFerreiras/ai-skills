//! Claude Code print mode. Protocol: https://code.claude.com/docs/en/agent-sdk/typescript
use super::*;

pub fn launch(req: &Request) -> Result<Launch> {
    // Unsupported levels silently downgrade. Use full IDs from the effort table:
    // https://code.claude.com/docs/en/model-config#adjust-effort-level
    let xhigh = match req.model.as_str() {
        "claude-opus-4-6" | "claude-sonnet-4-6" => false,
        "claude-opus-4-7" | "claude-opus-4-8" | "claude-opus-5" | "claude-opus-5-5"
        | "claude-sonnet-5" | "claude-sonnet-5-5" | "claude-haiku-5-5" | "claude-fable-5"
        | "claude-fable-5-1" | "claude-fable-5-2" => true,
        _ => return Err("expected a supported full Claude model ID".into()),
    };
    if !matches!(req.effort.as_str(), "low" | "medium" | "high" | "max")
        && !(xhigh && req.effort == "xhigh")
    {
        return Err("unsupported Claude effort for this model".into());
    }
    Ok(Launch {
        args: [
            "--print",
            "--verbose",
            "--output-format",
            "stream-json",
            "--safe-mode",
            "--setting-sources",
            "",
            "--disable-slash-commands",
            "--tools",
            "",
            "--disallowedTools",
            "mcp__*",
            "--permission-mode",
            "dontAsk",
            "--no-session-persistence",
            "--model",
            &req.model,
            "--effort",
            &req.effort,
        ]
        .into_iter()
        .map(String::from)
        .collect(),
        input: req.prompt.as_bytes().to_vec(),
        env: vec![
            // This variable outranks --effort. Managed limits can still apply.
            ("CLAUDE_CODE_EFFORT_LEVEL".into(), req.effort.clone()),
            (
                "CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK".into(),
                "1".into(),
            ),
            ("CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK".into(), "1".into()),
            ("DISABLE_UPDATES".into(), "1".into()),
        ],
    })
}

pub fn event(e: &mut Evidence, v: &Value) {
    if e.error.is_some() {
        return;
    }
    let kind = v["type"].as_str().unwrap();
    let subtype = v["subtype"].as_str().unwrap_or_default();
    if kind == "system" && subtype == "init" {
        if e.session.is_some() || !v["tools"].as_array().is_some_and(Vec::is_empty) {
            e.error = Some("unexpected Claude initialization");
            return;
        }
        e.session(&v["session_id"]);
        // CLI init normally omits effort. Check any explicit override it reports.
        if let Some((model, effort)) = &e.expected
            && (v["model"] != model.as_str()
                || v.get("effort").is_some_and(|x| x != effort.as_str()))
        {
            e.error = Some("Claude model or effort changed");
        }
        return;
    }
    if matches!(kind, "assistant" | "result") {
        if e.session.is_none() || e.complete {
            e.error = Some("unexpected Claude event order");
            return;
        }
        e.session(&v["session_id"]);
        if e.error.is_some() {
            return;
        }
    }
    match (kind, subtype) {
        ("assistant", _) => assistant(e, v),
        ("result", "success")
            if v["is_error"] == false
                && v["stop_reason"] == "end_turn"
                && v.get("terminal_reason").is_none_or(|x| x == "completed")
                && v["permission_denials"]
                    .as_array()
                    .is_some_and(Vec::is_empty) =>
        {
            let Some(text) = v["result"].as_str().filter(|s| !s.trim().is_empty()) else {
                e.error = Some("missing Claude result");
                return;
            };
            if !e.text.is_empty() && e.text.trim() != text.trim() {
                e.error = Some("Claude assistant contradicted by result");
                return;
            }
            e.text = text.into();
            e.complete = true;
        }
        ("result" | "error", _)
        | ("system", "model_refusal_fallback" | "model_refusal_no_fallback") => {
            e.error = Some("Claude failed or refused")
        }
        ("tool_use" | "tool_progress", _) | ("system", "permission_denied") => {
            e.error = Some("unexpected Claude tool use")
        }
        _ => {}
    }
}

fn assistant(e: &mut Evidence, v: &Value) {
    let msg = &v["message"];
    if !v["error"].is_null()
        || v["aborted"] == true
        || !v["parent_tool_use_id"].is_null()
        || (!msg["stop_reason"].is_null() && msg["stop_reason"] != "end_turn")
        || e.expected
            .as_ref()
            .is_some_and(|(model, _)| msg["model"] != model.as_str())
    {
        e.error = Some("unexpected Claude assistant response");
        return;
    }
    let Some(blocks) = msg["content"].as_array() else {
        e.error = Some("missing Claude content");
        return;
    };
    // Surface blockers before the result, but never count assistant text as completion.
    for block in blocks {
        match (block["type"].as_str(), block["text"].as_str()) {
            (Some("text"), Some(text))
                if block.get("role").is_none_or(|role| role == "assistant") =>
            {
                e.text.push_str(text)
            }
            (Some("thinking" | "redacted_thinking"), _) => {}
            _ => e.error = Some("unexpected Claude content or tool use"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    const MODEL: &str = "claude-sonnet-4-6";

    #[test]
    fn pins_supported_pairs_and_keeps_prompt_on_stdin() {
        let mut req: Request = serde_json::from_value(json!({
            "job":"fixture","program":"claude.exe","harness":"claude","model":MODEL,
            "effort":"high","deadline_ms":1,"prompt":"--model other\nλ"
        }))
        .unwrap();
        let launch_spec = launch(&req).unwrap();
        assert_eq!(launch_spec.input, req.prompt.as_bytes());
        assert!(launch_spec.args.ends_with(&[
            "--model".into(),
            MODEL.into(),
            "--effort".into(),
            "high".into()
        ]));
        assert!(launch_spec.args.windows(2).any(|w| w == ["--tools", ""]));
        assert!(!launch_spec.args.contains(&req.prompt));
        req.effort = "xhigh".into();
        assert!(launch(&req).is_err());
        req.model = "claude-opus-4-8".into();
        assert!(launch(&req).is_ok());
        req.model = "opus".into();
        assert!(launch(&req).is_err());
    }

    // Synthetic stream-json fixtures, derived from SDKSystemMessage and SDKResultMessage.
    fn expected() -> Evidence {
        Evidence {
            expected: Some((MODEL.into(), "high".into())),
            ..Evidence::default()
        }
    }

    fn initialized() -> Evidence {
        let mut e = expected();
        e.event(Harness::Claude, br#"{"type":"system","subtype":"init","session_id":"s","model":"claude-sonnet-4-6","tools":[]}"#);
        e
    }

    fn result(text: &str) -> Value {
        json!({"type":"result","subtype":"success","session_id":"s","is_error":false,
            "stop_reason":"end_turn","permission_denials":[],"result":text})
    }

    #[test]
    fn requires_matching_initialization_without_tools() {
        let mut missing = expected();
        event(&mut missing, &result("text"));
        assert!(missing.error.is_some());
        for (field, bad) in [
            ("model", json!("other")),
            ("effort", json!("low")),
            ("tools", json!(["Bash"])),
            ("session_id", Value::Null),
        ] {
            let mut e = expected();
            let mut init = json!({"type":"system","subtype":"init","session_id":"s",
                "model":MODEL,"effort":"high","tools":[]});
            init[field] = bad;
            event(&mut e, &init);
            assert!(e.error.is_some(), "{init}");
        }
    }

    #[test]
    fn announces_blocker_before_completion_and_uses_final_text_once() {
        let mut e = initialized();
        e.event(Harness::Claude, br#"{"type":"assistant","session_id":"s","message":{"model":"claude-sonnet-4-6","content":[{"type":"thinking","thinking":"private"},{"type":"text","text":"BLOCKED: input"}]}}"#);
        assert!(e.blocked() && !e.complete && e.error.is_none());
        event(&mut e, &result("BLOCKED: input"));
        assert!(e.complete && e.error.is_none());
        assert_eq!(e.text, "BLOCKED: input");
    }

    #[test]
    fn rejects_errors_refusals_incomplete_or_conflicting_results() {
        for (field, bad) in [
            ("session_id", json!("other")),
            ("is_error", json!(true)),
            ("subtype", json!("error_max_turns")),
            ("stop_reason", json!("refusal")),
            ("stop_reason", json!("max_tokens")),
            ("stop_reason", Value::Null),
            ("terminal_reason", json!("aborted_streaming")),
            ("result", json!(" ")),
            ("permission_denials", json!([{"tool_name":"Bash"}])),
        ] {
            let mut e = initialized();
            let mut invalid = result("text");
            invalid[field] = bad;
            event(&mut e, &invalid);
            event(&mut e, &result("later"));
            assert!(e.error.is_some() && !e.complete, "{invalid}");
        }
    }

    #[test]
    fn rejects_unapproved_model_or_tool_even_before_a_success() {
        for input in [
            json!({"type":"assistant","session_id":"s","message":{"model":"other","content":[]}}),
            json!({"type":"assistant","session_id":"s","message":{"model":MODEL,"content":[{"type":"tool_use"}]}}),
            json!({"type":"system","subtype":"model_refusal_fallback"}),
            json!({"type":"error"}),
        ] {
            let mut e = initialized();
            event(&mut e, &input);
            event(&mut e, &result("later"));
            assert!(e.error.is_some() && !e.complete, "{input}");
        }
    }
}
