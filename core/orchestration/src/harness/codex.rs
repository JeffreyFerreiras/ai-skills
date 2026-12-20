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
