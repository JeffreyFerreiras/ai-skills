//! Cursor Agent 2026.12.15-99da7c2, ACP over private stdio.
//! Updates carry a session ID but no turn ID. Keep exactly one prompt in
//! flight, including while waiting for a cancellation to take effect.
use super::stdio::{Event, Wire, uuid};
use crate::{
    Request, Result,
    harness::{Harness, Launch, cursor_prefix},
};
use serde_json::{Value, json};

enum Phase {
    Initialize,
    Session,
    Mode,
    Model,
    Idle,
    Prompt {
        id: String,
        correction: bool,
        delivered: bool,
        output: String,
        pending: Option<(String, String)>,
    },
}

pub struct Adapter {
    phase: Phase,
    session: Option<String>,
    model: String,
    replay_user: bool,
    replay_answer: bool,
}

fn request(id: &str, method: &str, params: Value) -> Event {
    Event::Write(json!({"jsonrpc":"2.0","id":id,"method":method,"params":params}))
}

fn check_config(result: &Value, id: &str, value: &str) -> Result<()> {
    let options = result["configOptions"]
        .as_array()
        .ok_or("missing Cursor configuration")?;
    let mut matches = options.iter().filter(|o| o["id"] == id);
    if !matches.next().is_some_and(|o| o["currentValue"] == value) || matches.next().is_some() {
        return Err("unverified Cursor configuration".into());
    }
    Ok(())
}

impl Wire for Adapter {
    fn open(r: &Request, prior: Option<&str>) -> Result<(Self, Launch)> {
        if r.harness != Harness::Cursor || prior.is_some_and(|id| !uuid(id)) {
            return Err("invalid Cursor dialog".into());
        }
        let mut args = cursor_prefix(r)?;
        args.extend(
            [
                "--disable-project-configs",
                "--exclude-workspace-context",
                "--disable-auto-update",
                "--mode=ask",
                "--model",
                &r.model,
                "acp",
            ]
            .map(String::from),
        );
        Ok((
            Self {
                phase: Phase::Initialize,
                session: prior.map(String::from),
                model: r.model.clone(),
                replay_user: false,
                replay_answer: false,
            },
            Launch {
                args,
                input: vec![],
                env: vec![],
            },
        ))
    }

    fn begin(&mut self) -> Result<Vec<Event>> {
        Ok(vec![request(
            "init",
            "initialize",
            json!({
                "protocolVersion":1, "clientCapabilities":{},
                "clientInfo":{"name":"orchestrator","version":env!("CARGO_PKG_VERSION")}
            }),
        )])
    }

    fn send(&mut self, id: &str, text: &str, steer: bool) -> Result<Vec<Event>> {
        // Cursor processes slash commands locally, including clipboard writes.
        if text
            .trim_start_matches(|c: char| c.is_whitespace() || c == '\u{feff}')
            .starts_with('/')
        {
            return Err("Cursor slash commands are unsupported".into());
        }
        match (&mut self.phase, steer) {
            (Phase::Idle, false) => Ok(vec![self.prompt(id, text, false)]),
            (
                Phase::Prompt {
                    delivered: true,
                    pending,
                    ..
                },
                true,
            ) if pending.is_none() => {
                *pending = Some((id.into(), text.into()));
                Ok(vec![Event::Write(
                    json!({"jsonrpc":"2.0","method":"session/cancel",
                    "params":{"sessionId":self.session}}),
                )])
            }
            _ => Err("unexpected Cursor prompt".into()),
        }
    }

    fn receive(&mut self, msg: Value) -> Result<Vec<Event>> {
        if msg["jsonrpc"] != "2.0" {
            return Err("invalid Cursor protocol".into());
        }
        if msg.get("method").is_some() {
            if msg["method"] != "session/update"
                || msg.get("id").is_some()
                || msg.get("result").is_some()
                || msg.get("error").is_some()
            {
                return Err("unexpected Cursor request or notification".into());
            }
            return self.update(&msg["params"]);
        }
        let expected = match &self.phase {
            Phase::Initialize => "init",
            Phase::Session => "session",
            Phase::Mode => "mode",
            Phase::Model => "model",
            Phase::Prompt { id, .. } => id,
            Phase::Idle => return Err("unsolicited Cursor response".into()),
        };
        if msg["id"] != expected || msg.get("params").is_some() {
            return Err("mismatched Cursor response".into());
        }
        if let Some(error) = msg.get("error") {
            if msg.get("result").is_some()
                || !error["code"].is_i64()
                || !error["message"].is_string()
            {
                return Err("invalid Cursor error".into());
            }
            return Ok(vec![Event::Failed(if error["code"] == -32000 {
                "Cursor authentication required"
            } else {
                "Cursor request failed"
            })]);
        }
        if !msg["result"].is_object() {
            return Err("missing Cursor result".into());
        }
        self.result(&msg["result"])
    }
}

impl Adapter {
    fn prompt(&mut self, id: &str, text: &str, correction: bool) -> Event {
        self.phase = Phase::Prompt {
            id: id.into(),
            correction,
            delivered: false,
            output: String::new(),
            pending: None,
        };
        request(
            id,
            "session/prompt",
            json!({"sessionId":self.session,
            "prompt":[{"type":"text","text":text}]}),
        )
    }

    fn result(&mut self, result: &Value) -> Result<Vec<Event>> {
        let event = match &mut self.phase {
            Phase::Initialize => {
                if result["protocolVersion"] != 1
                    || result["agentCapabilities"]["loadSession"] != true
                {
                    return Err("unsupported Cursor capabilities".into());
                }
                self.phase = Phase::Session;
                let mut params = json!({"cwd":std::env::current_dir()?,"mcpServers":[]});
                let method = if let Some(id) = &self.session {
                    params["sessionId"] = json!(id);
                    "session/load"
                } else {
                    "session/new"
                };
                request("session", method, params)
            }
            Phase::Session => {
                // loadSession returns no ID and can silently skip missing
                // history. Require a replay on the exact requested session.
                if let Some(id) = &self.session {
                    if !self.replay_answer || result.get("sessionId").is_some_and(|v| v != id) {
                        return Err("unverified Cursor history".into());
                    }
                } else {
                    self.session = Some(
                        result["sessionId"]
                            .as_str()
                            .filter(|id| uuid(id))
                            .ok_or("invalid Cursor session")?
                            .into(),
                    );
                }
                self.phase = Phase::Mode;
                request(
                    "mode",
                    "session/set_config_option",
                    json!({
                        "sessionId":self.session,"configId":"mode","value":"ask"
                    }),
                )
            }
            Phase::Mode => {
                check_config(result, "mode", "ask")?;
                self.phase = Phase::Model;
                // The startup model can fall back to a default variant.
                // Select the requested ACP variant explicitly and check it.
                request(
                    "model",
                    "session/set_config_option",
                    json!({
                        "sessionId":self.session,"configId":"model","value":self.model
                    }),
                )
            }
            Phase::Model => {
                check_config(result, "mode", "ask")?;
                check_config(result, "model", &self.model)?;
                self.phase = Phase::Idle;
                Event::Ready(self.session.clone().ok_or("missing Cursor session")?)
            }
            Phase::Prompt {
                pending, output, ..
            } => match result["stopReason"].as_str() {
                Some("cancelled") => {
                    let (id, text) = pending.take().ok_or("unrequested Cursor cancellation")?;
                    self.prompt(&id, &text, true)
                }
                Some("end_turn") if !output.trim().is_empty() => {
                    let mut events = vec![];
                    if pending.is_some() {
                        events.push(Event::Discarded);
                    }
                    events.push(Event::Answer(std::mem::take(output)));
                    self.phase = Phase::Idle;
                    return Ok(events);
                }
                _ => return Err("incomplete Cursor response".into()),
            },
            Phase::Idle => return Err("unexpected Cursor result".into()),
        };
        Ok(vec![event])
    }

    fn update(&mut self, params: &Value) -> Result<Vec<Event>> {
        let id = self.session.as_deref().ok_or("early Cursor update")?;
        if params["sessionId"] != id {
            return Err("mismatched Cursor session".into());
        }
        let update = &params["update"];
        let kind = update["sessionUpdate"]
            .as_str()
            .ok_or("missing Cursor update")?;
        match kind {
            "session_info_update" | "available_commands_update" => return Ok(vec![]),
            "current_mode_update" if update["currentModeId"] == "ask" => return Ok(vec![]),
            "agent_message_chunk" | "agent_thought_chunk" | "user_message_chunk"
                if update["content"]["type"] == "text" => {}
            _ => return Err("unsupported Cursor mode, tool or update".into()),
        }
        let chunk = update["content"]["text"]
            .as_str()
            .ok_or("invalid Cursor text")?;
        if matches!(self.phase, Phase::Session) {
            if kind == "user_message_chunk" {
                self.replay_user = !chunk.trim().is_empty();
                self.replay_answer = false;
            } else if self.replay_user && kind == "agent_message_chunk" && !chunk.trim().is_empty()
            {
                self.replay_answer = true;
            }
            return Ok(vec![]);
        }
        let Phase::Prompt {
            correction,
            delivered,
            output,
            ..
        } = &mut self.phase
        else {
            return Err("unexpected Cursor stream".into());
        };
        if kind == "user_message_chunk" || chunk.contains('\0') {
            return Err("unexpected Cursor content".into());
        }
        let mut events = vec![];
        if chunk.is_empty() {
            return Ok(events);
        }
        // This CLI also reports some backend failures as a text chunk
        // followed by end_turn. Never expose its diagnostics as an answer.
        if kind == "agent_message_chunk"
            && (chunk.starts_with("\n\nError: ")
                || matches!(
                    chunk,
                    "\n\nPlease sign in to continue"
                        | "\n\nUpgrade your plan to continue"
                        | "\n\nAdd a payment method to continue"
                        | "\n\nCheck your settings to continue"
                ))
        {
            return Err("Cursor backend error".into());
        }
        // No inbox receipt in ACP. Only assistant activity proves delivery.
        if !*delivered {
            *delivered = true;
            if *correction {
                events.push(Event::Steered);
            } else {
                events.extend([Event::Accepted, Event::Delivered]);
            }
        }
        if kind == "agent_message_chunk" {
            if output.len() + chunk.len() > 64 << 10 {
                return Err("Cursor output exceeded limit".into());
            }
            output.push_str(chunk);
            events.push(Event::Preview(output.clone()));
        }
        Ok(events)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const SESSION: &str = "12345678-1234-4abc-8def-123456789abc";

    fn reply(id: &str, result: Value) -> Value {
        json!({"jsonrpc":"2.0","id":id,"result":result})
    }

    fn chunk(kind: &str, text: &str) -> Value {
        json!({"jsonrpc":"2.0","method":"session/update",
        "params":{"sessionId":SESSION,"update":{
             "sessionUpdate":kind,"content":{"type":"text","text":text}
         }}})
    }

    fn start(prior: Option<&str>) -> Result<Adapter> {
        let req: Request = serde_json::from_value(json!({
            "harness":"cursor","program":"agent.exe","job":"job","prompt":"private",
            "deadline_ms":10,"model":"gpt-5","effort":"default"
        }))?;
        let (mut a, launch) = Adapter::open(&req, prior)?;
        assert!(launch.input.is_empty());
        assert!(launch.args.iter().any(|s| s == "--mode=ask"));
        assert!(
            !launch
                .args
                .iter()
                .any(|s| matches!(s.as_str(), "--trust" | "--force" | "private"))
        );
        let init = a.begin()?;
        assert!(matches!(init.as_slice(),[Event::Write(v)] if v["method"]=="initialize"));
        let session = a.receive(reply(
            "init",
            json!({"protocolVersion":1,"agentCapabilities":{"loadSession":true}}),
        ))?;
        let method = if prior.is_some() {
            "session/load"
        } else {
            "session/new"
        };
        assert!(
            matches!(session.as_slice(),[Event::Write(v)] if v["method"]==method
            && v["params"]["mcpServers"]==json!([]) && v["params"]["sessionId"].as_str()==prior)
        );
        Ok(a)
    }

    fn config(model: &str) -> Value {
        json!({"configOptions":[{"id":"mode","currentValue":"ask"},{"id":"model","currentValue":model}]})
    }

    fn prompt() -> Result<Adapter> {
        let mut a = start(None)?;
        a.receive(reply("session", json!({"sessionId":SESSION})))?;
        a.receive(reply("mode", config("auto")))?;
        let ready = a.receive(reply("model", config("gpt-5")))?;
        assert!(matches!(ready.as_slice(),[Event::Ready(id)] if id==SESSION));
        assert!(a.send("cmd", " \u{feff}/copy-request-id", false).is_err());
        let send = a.send("a", "prompt", false)?;
        assert!(
            matches!(send.as_slice(),[Event::Write(v)] if v["id"]=="a" && v["method"]=="session/prompt")
        );
        Ok(a)
    }

    #[test]
    fn cancel_then_replace_only_on_correlated_confirmation() -> Result<()> {
        let mut a = prompt()?;
        let thought = a.receive(chunk("agent_thought_chunk", "private"))?;
        assert!(matches!(
            thought.as_slice(),
            [Event::Accepted, Event::Delivered]
        ));
        let cancel = a.send("b", "corrected", true)?;
        assert!(
            matches!(cancel.as_slice(),[Event::Write(v)] if v["method"]=="session/cancel" && v.get("id").is_none())
        );
        let old = a.receive(chunk("agent_message_chunk", "old"))?;
        assert!(matches!(old.as_slice(),[Event::Preview(v)] if v=="old"));
        let next = a.receive(reply("a", json!({"stopReason":"cancelled"})))?;
        assert!(
            matches!(next.as_slice(),[Event::Write(v)] if v["id"]=="b" && v["params"]["prompt"][0]["text"]=="corrected")
        );
        let fresh = a.receive(chunk("agent_message_chunk", "new"))?;
        assert!(matches!(fresh.as_slice(),[Event::Steered,Event::Preview(v)] if v=="new"));
        a.receive(chunk("agent_message_chunk", " answer"))?;
        let answer = a.receive(reply("b", json!({"stopReason":"end_turn"})))?;
        assert!(matches!(answer.as_slice(),[Event::Answer(v)] if v=="new answer"));
        Ok(())
    }

    #[test]
    fn completion_wins_cancel_race() -> Result<()> {
        let mut a = prompt()?;
        a.receive(chunk("agent_message_chunk", "original"))?;
        a.send("b", "correction", true)?;
        let final_events = a.receive(reply("a", json!({"stopReason":"end_turn"})))?;
        assert!(
            matches!(final_events.as_slice(),[Event::Discarded,Event::Answer(v)] if v=="original")
        );
        Ok(())
    }

    #[test]
    fn require_replay_and_explicit_model() -> Result<()> {
        let mut a = start(Some(SESSION))?;
        assert!(a.receive(reply("session", json!({}))).is_err());
        let mut a = start(Some(SESSION))?;
        assert!(
            a.receive(chunk("user_message_chunk", "original"))?
                .is_empty()
        );
        assert!(
            a.receive(chunk("agent_message_chunk", "history"))?
                .is_empty()
        );
        a.receive(reply("session", json!({})))?;
        a.receive(reply("mode", config("auto")))?;
        assert!(a.receive(reply("model", config("auto"))).is_err());
        Ok(())
    }

    #[test]
    fn fail_closed_on_invalid_or_dangerous_messages() -> Result<()> {
        let mut wrong = chunk("agent_message_chunk", "unexpected");
        wrong["params"]["sessionId"] = json!("other");
        for invalid in [
            wrong,
            chunk("tool_call", "tool"),
            chunk("current_mode_update", "agent"),
            chunk("user_message_chunk", "other user"),
            chunk("agent_message_chunk", "\n\nError: sensitive"),
            chunk(
                "agent_message_chunk",
                "\n\nAdd a payment method to continue",
            ),
            chunk("agent_message_chunk", &"x".repeat(65537)),
            reply("a", json!({"stopReason":"cancelled"})),
            reply("a", json!({"stopReason":"end_turn"})),
            reply("b", json!({"stopReason":"end_turn"})),
            json!({"jsonrpc":"2.0","id":5,"method":"session/request_permission","params":{}}),
        ] {
            assert!(prompt()?.receive(invalid).is_err());
        }
        let error = start(None)?.receive(json!({"jsonrpc":"2.0","id":"session","error":{
            "code":-32000,"message":"sensitive"
        }}))?;
        assert!(matches!(
            error.as_slice(),
            [Event::Failed("Cursor authentication required")]
        ));
        Ok(())
    }
}
