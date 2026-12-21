use super::*;

pub fn launch(req: &Request) -> Result<Launch> {
    if !matches!(req.effort.as_str(), "low" | "medium" | "high" | "xhigh") {
        return Err("unsupported Codex effort".into());
    }
    Ok(Launch {
        args: vec![
            "--no-daemon".into(),
            "-a".into(),
            "never".into(),
            "exec".into(),
            "--ephemeral".into(),
            "--json".into(),
            "-s".into(),
            "read-only".into(),
            "-m".into(),
            req.model.clone(),
            "-c".into(),
            format!("model_reasoning_effort=\"{}\"", req.effort),
            "-".into(),
        ],
        input: req.prompt.as_bytes().to_vec(),
        env: vec![],
    })
}

pub fn event(e: &mut Evidence, v: &Value) {
    match v["type"].as_str().unwrap() {
        "thread.started" if e.session.is_none() => e.session(&v["thread_id"]),
        "error" | "turn.failed" => e.error = Some("provider error"),
        "thread.started" => e.error = Some("duplicate thread initialization"),
        _ if e.session.is_none() => e.error = Some("missing thread initialization"),
        "item.completed" if v["item"]["type"] == "agent_message" => {
            if let Some(s) = v["item"]["text"].as_str() {
                e.text = s.into()
            } else {
                e.error = Some("missing text")
            }
        }
        "turn.completed" if !e.text.trim().is_empty() => e.complete = true,
        "turn.started" | "item.started" | "item.updated" | "item.completed" => {}
        _ => e.error = Some("unexpected Codex event or order"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn request(effort: &str) -> Request {
        serde_json::from_value(json!({
            "job":"fixture","program":"codex.exe","harness":"codex","model":"gpt-5",
            "effort":effort,"deadline_ms":1,"prompt":"prompt λ"
        }))
        .unwrap()
    }

    #[test]
    fn launch_pins_ephemeral_read_only_exec_and_prompt_on_stdin() {
        for effort in ["low", "medium", "high", "xhigh"] {
            let req = request(effort);
            let spec = launch(&req).unwrap();
            assert_eq!(spec.input, req.prompt.as_bytes());
            assert_eq!(
                spec.args,
                vec![
                    "--no-daemon",
                    "-a",
                    "never",
                    "exec",
                    "--ephemeral",
                    "--json",
                    "-s",
                    "read-only",
                    "-m",
                    "gpt-5",
                    "-c",
                    &format!("model_reasoning_effort=\"{effort}\""),
                    "-",
                ]
            );
            assert!(spec.env.is_empty());
            assert!(!spec.args.contains(&req.prompt));
        }
        assert!(launch(&request("default")).is_err());
        assert!(launch(&request("")).is_err());
    }

    fn started() -> Evidence {
        let mut e = Evidence::default();
        event(&mut e, &json!({"type":"thread.started","thread_id":"thread-1"}));
        e
    }

    #[test]
    fn event_requires_one_thread_start_before_other_events() {
        let mut early = Evidence::default();
        event(&mut early, &json!({"type":"item.started"}));
        assert_eq!(early.error, Some("missing thread initialization"));

        let mut e = started();
        assert_eq!(e.session.as_deref(), Some("thread-1"));
        assert!(e.error.is_none());
        event(&mut e, &json!({"type":"thread.started","thread_id":"thread-2"}));
        assert_eq!(e.error, Some("duplicate thread initialization"));
        assert_eq!(e.session.as_deref(), Some("thread-1"));
    }

    #[test]
    fn event_records_agent_text_and_completion_only_with_text() {
        let mut e = started();
        event(&mut e, &json!({"type":"turn.started"}));
        event(&mut e, &json!({"type":"item.completed","item":{"type":"agent_message","text":"answer"}}));
        assert_eq!(e.text, "answer");
        assert!(e.error.is_none() && !e.complete);
        event(&mut e, &json!({"type":"turn.completed"}));
        assert!(e.complete && e.error.is_none());

        let mut empty = started();
        event(&mut empty, &json!({"type":"turn.completed"}));
        assert!(!empty.complete);
        assert_eq!(empty.error, Some("unexpected Codex event or order"));
    }

    #[test]
    fn event_rejects_bad_text_provider_errors_and_unknown_types() {
        let mut missing = started();
        event(&mut missing, &json!({"type":"item.completed","item":{"type":"agent_message","text":1}}));
        assert_eq!(missing.error, Some("missing text"));

        for kind in ["error", "turn.failed"] {
            let mut e = started();
            event(&mut e, &json!({"type":kind}));
            assert_eq!(e.error, Some("provider error"), "{kind}");
        }

        let mut unknown = started();
        event(&mut unknown, &json!({"type":"surprise"}));
        assert_eq!(unknown.error, Some("unexpected Codex event or order"));
    }
}
