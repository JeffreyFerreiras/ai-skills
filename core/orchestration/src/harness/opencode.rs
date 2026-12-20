use super::*;

pub fn launch(req: &Request) -> Result<Launch> {
    if !req.model.contains('/') || req.model.contains('#') || req.prompt.starts_with('-') {
        return Err("expected provider/model and a non-option prompt".into());
    }
    // No tool use for this initial, noninteractive slice.
    Ok(Launch {
        args: vec![
            "run".into(),
            "--standalone".into(),
            "--agent".into(),
            "build".into(),
            "--format".into(),
            "json".into(),
            "--model".into(),
            format!("{}#{}", req.model, req.effort),
            req.prompt.clone(),
        ],
        input: vec![],
        env: vec![(
            "OPENCODE_CONFIG_CONTENT".into(),
            r#"{"permission":{"*":"deny"}}"#.into(),
        )],
    })
}

pub fn event(e: &mut Evidence, v: &Value) {
    let part = &v["part"];
    let kind = v["type"].as_str().unwrap();
    for id in [v.get("sessionID"), part.get("sessionID")]
        .into_iter()
        .flatten()
    {
        e.session(id);
        if e.session.as_deref() != id.as_str() {
            return;
        }
    }
    // OpenCode's native parts carry messageID. Compact streams may omit it,
    // but once present, all subsequent response parts must agree.
    if kind == "step_start" {
        e.message = None;
    }
    if matches!(kind, "step_start" | "text" | "step_finish") {
        if let Some(id) = part.get("messageID") {
            let Some(id) = id
                .as_str()
                .filter(|s| !s.trim().is_empty() && s.len() <= 160)
            else {
                e.error = Some("invalid message ID");
                return;
            };
            if e.message.as_deref().is_some_and(|old| old != id) {
                e.error = Some("message changed");
                return;
            }
            e.message = Some(id.into());
        } else if e.message.is_some() {
            e.error = Some("missing message ID");
            return;
        }
    }
    match kind {
        "step_start" if !e.step_open && e.session.is_some() => {
            e.step_open = true;
            e.complete = false;
            e.text.clear()
        }
        "text" if e.step_open => {
            if part.get("type").is_some_and(|kind| kind != "text")
                || part["synthetic"] == true
                || part["ignored"] == true
                || !part["tool"].is_null()
            {
                e.error = Some("unexpected text source");
                return;
            }
            if let Some(t) = v["part"]["text"].as_str() {
                e.text.push_str(t)
            } else {
                e.error = Some("missing text")
            }
        }
        "step_finish" if e.step_open => {
            e.step_open = false;
            if matches!(part["reason"].as_str(), Some("stop" | "end_turn"))
                && !e.text.trim().is_empty()
            {
                e.complete = true;
            } else {
                e.error = Some("unsuccessful or empty step");
            }
        }
        "error" => {
            let err = &v["error"];
            e.error = Some(
                if err["name"] == "APIError"
                    && err["data"]["statusCode"] == 503
                    && err["data"]["isRetryable"] == true
                {
                    "provider unavailable"
                } else {
                    "provider error"
                },
            );
        }
        "tool_use" => e.error = Some("unexpected tool use"),
        "reasoning" | "progress" | "metadata" => {}
        _ => e.error = Some("unexpected OpenCode event or order"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn session_and_assistant_message_must_stay_bound() {
        let start = json!({"type":"step_start","sessionID":"s",
            "part":{"type":"step-start","messageID":"m","sessionID":"s"}});
        let answer = json!({"type":"text","sessionID":"s","part":{
            "type":"text","role":"assistant","messageID":"m","sessionID":"s","text":"BLOCKED: capacity"}});
        let stop = json!({"type":"step_finish","sessionID":"s","part":{
            "type":"step-finish","reason":"stop","messageID":"m","sessionID":"s"}});
        let parse = |answer: &Value| {
            let mut e = Evidence::default();
            for v in [&start, answer, &stop] {
                e.event(Harness::Opencode, v.to_string().as_bytes());
            }
            e
        };
        let ok = parse(&answer);
        assert!(ok.blocked() && ok.complete && ok.error.is_none());
        for field in ["messageID", "sessionID", "role"] {
            let mut forged = answer.clone();
            forged["part"][field] = json!("other");
            let e = parse(&forged);
            assert!(!e.blocked() && !e.complete && e.text.is_empty() && e.error.is_some());
        }
    }
}
