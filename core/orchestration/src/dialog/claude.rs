//! Claude Code 2.1.353 stream-json. The interrupt RPC only acknowledges a
//! request. Wait for the original command's cancellation before correcting it.
use super::stdio::{Event, Wire};
use crate::{
    Request, Result,
    harness::{self, Evidence, Harness, Launch},
    sha256, valid_id,
};
use serde_json::{Value, json};
use std::path::Path;

#[derive(Default, PartialEq)]
enum Stage {
    #[default]
    Starting,
    Idle,
    Sent,
    Queued,
    Started,
    Initialized,
    Delivered,
    Aborted,
    Answered,
    Completed,
}

#[derive(Default)]
struct Command {
    uuid: String,
    text: String,
    steer: bool,
}

#[derive(Default)]
pub struct Adapter {
    job: String,
    session: String,
    model: String,
    effort: String,
    stage: Stage,
    current: Command,
    correction: Option<Command>,
    interrupt_ack: bool,
    evidence: Evidence,
    api_id: String,
    text_block: Option<u64>,
    preview: String,
}

fn uuid(hex: &str) -> String {
    format!(
        "{}-{}-{}-{}-{}",
        &hex[..8],
        &hex[8..12],
        &hex[12..16],
        &hex[16..20],
        &hex[20..32]
    )
}

fn control(id: &str, subtype: &str) -> Event {
    Event::Write(json!({"type":"control_request","request_id":id,"request":{"subtype":subtype}}))
}

impl Wire for Adapter {
    fn open(r: &Request, prior: Option<&str>) -> Result<(Self, Launch)> {
        if r.harness != Harness::Claude || !valid_id(&r.job) {
            return Err("invalid Claude dialog".into());
        }
        // Share the one-shot model/effort allowlist and safe-mode tool policy.
        let mut launch = harness::launch(r)?;
        launch.input.clear();
        launch.args.retain(|s| s != "--no-session-persistence");
        if prior.is_some_and(|id| !super::stdio::uuid(id)) {
            return Err("invalid Claude continuation".into());
        }
        let session = prior.map_or_else(|| uuid(&r.job), str::to_owned);
        launch.args.extend([
            "--input-format".into(),
            "stream-json".into(),
            "--include-partial-messages".into(),
            "--replay-user-messages".into(),
            if prior.is_some() {
                "--resume"
            } else {
                "--session-id"
            }
            .into(),
            session.clone(),
        ]);
        Ok((
            Self {
                job: r.job.clone(),
                session,
                model: r.model.clone(),
                effort: r.effort.clone(),
                ..Self::default()
            },
            launch,
        ))
    }

    fn begin(&mut self) -> Result<Vec<Event>> {
        Ok(vec![control(&self.job, "initialize")])
    }

    fn send(&mut self, id: &str, text: &str, steer: bool) -> Result<Vec<Event>> {
        // Command IDs are unique within a job but may recur after --resume.
        let command = Command {
            uuid: uuid(&sha256(format!("{}:{id}", self.job).as_bytes())),
            text: text.into(),
            steer,
        };
        if !steer && self.stage == Stage::Idle {
            return Ok(vec![self.submit(command)]);
        }
        if !steer || self.correction.is_some() {
            return Err("overlapping Claude commands".into());
        }
        if self.stage != Stage::Delivered {
            return Ok(vec![Event::Discarded]);
        }
        let interrupt = control(&command.uuid, "interrupt");
        self.correction = Some(command);
        Ok(vec![interrupt])
    }

    fn receive(&mut self, v: Value) -> Result<Vec<Event>> {
        let kind = v["type"].as_str().ok_or("missing Claude event type")?;
        if kind == "control_response" {
            return self.control_ack(&v["response"]);
        }
        if v["session_id"] != self.session
            || !v["parent_tool_use_id"].is_null()
            || !v["error"].is_null()
            || (kind != "result" && v["is_error"] == true)
            || v.get("user_message_uuids")
                .is_some_and(|ids| *ids != json!([self.current.uuid]))
            || v.get("user_message_uuid")
                .is_some_and(|id| id != self.current.uuid.as_str())
        {
            return Err("unexpected Claude identity or error".into());
        }
        match kind {
            "command_lifecycle" => return self.lifecycle(&v),
            "system" if matches!(v["subtype"].as_str(), Some("ui_invalidate" | "status")) => {}
            "system" if v["subtype"] == "init" && self.stage == Stage::Started => {
                if v["permissionMode"] != "dontAsk"
                    || v["mcp_servers"] != json!([])
                    || v["claude_code_version"] != "2.1.353"
                    || Path::new(v["cwd"].as_str().ok_or("missing Claude workspace")?)
                        .canonicalize()?
                        != std::env::current_dir()?.canonicalize()?
                {
                    return Err("unverified Claude initialization".into());
                }
                self.verify(&v)?;
                self.stage = Stage::Initialized;
            }
            "user"
                if self.stage == Stage::Initialized
                    && v["uuid"] == self.current.uuid
                    && v["isReplay"] == true
                    && v["message"]["role"] == "user"
                    && v["message"]["content"] == self.current.text =>
            {
                self.stage = Stage::Delivered;
                return Ok(vec![if self.current.steer {
                    Event::Steered
                } else {
                    Event::Delivered
                }]);
            }
            "user"
                if self.interrupt_ack
                    && self.stage == Stage::Delivered
                    && v["message"]
                        == json!({"role":"user","content":[{"type":"text","text":"[Request interrupted by user]"}]}) =>
                {}
            "stream_event" if self.stage == Stage::Delivered => return self.stream(&v),
            "assistant"
                if self.stage == Stage::Delivered
                    && v["user_message_uuid"] == self.current.uuid
                    && !self.api_id.is_empty()
                    && v["message"]["id"] == self.api_id
                    && v["message"]["role"] == "assistant" =>
            {
                if v["aborted"] != true {
                    self.verify(&v)?;
                } else if !self.interrupt_ack
                    || v["message"]["model"] != self.model
                    || v["message"]["content"].as_array().is_none_or(|blocks| {
                        blocks.iter().any(|b| {
                            !matches!(
                                b["type"].as_str(),
                                Some("text" | "thinking" | "redacted_thinking")
                            )
                        })
                    })
                {
                    return Err("unexpected Claude abort".into());
                } else {
                    // Never allow an aborted partial block to become an answer.
                    self.evidence.error = Some("aborted Claude block");
                }
            }
            "result"
                if self.stage == Stage::Delivered
                    && v["user_message_uuid"] == self.current.uuid
                    && v["permission_denials"] == json!([]) =>
            {
                if self.interrupt_ack
                    && v["terminal_reason"] == "aborted_streaming"
                    && v["subtype"] == "error_during_execution"
                    && v["is_error"] == true
                    && v["stop_reason"].is_null()
                {
                    self.stage = Stage::Aborted;
                } else if v["is_error"] == true {
                    return Ok(vec![Event::Failed("Claude execution failed")]);
                } else {
                    if v["terminal_reason"] != "completed"
                        || self.evidence.text.is_empty()
                        || self.preview != self.evidence.text
                    {
                        return Err("incomplete Claude answer".into());
                    }
                    self.verify(&v)?;
                    self.stage = Stage::Answered;
                }
            }
            _ => return Err("unexpected Claude event or tool request".into()),
        }
        Ok(vec![])
    }
}

impl Adapter {
    fn submit(&mut self, command: Command) -> Event {
        self.current = command;
        self.stage = Stage::Sent;
        self.interrupt_ack = false;
        self.api_id.clear();
        self.text_block = None;
        self.preview.clear();
        self.evidence = Evidence {
            expected: Some((self.model.clone(), self.effort.clone())),
            ..Evidence::default()
        };
        Event::Write(
            json!({"type":"user","session_id":self.session,"uuid":self.current.uuid,
            "parent_tool_use_id":null,"message":{"role":"user","content":self.current.text}}),
        )
    }

    fn control_ack(&mut self, r: &Value) -> Result<Vec<Event>> {
        if r["subtype"] != "success" || !r["response"].is_object() {
            return Err("Claude control request failed".into());
        }
        if self.stage == Stage::Starting && r["request_id"] == self.job {
            self.stage = Stage::Idle;
            return Ok(vec![Event::Ready(self.session.clone())]);
        }
        if self.interrupt_ack
            || r["response"]["still_queued"] != json!([])
            || self
                .correction
                .as_ref()
                .is_none_or(|c| r["request_id"] != c.uuid)
        {
            return Err("unverified Claude interruption".into());
        }
        self.interrupt_ack = true;
        self.finish()
    }

    fn lifecycle(&mut self, v: &Value) -> Result<Vec<Event>> {
        if v["command_uuid"] != self.current.uuid {
            return Err("wrong Claude command".into());
        }
        match (&self.stage, v["state"].as_str()) {
            (Stage::Sent, Some("queued")) => {
                self.stage = Stage::Queued;
                if !self.current.steer {
                    return Ok(vec![Event::Accepted]);
                }
            }
            (Stage::Queued, Some("started")) => self.stage = Stage::Started,
            (Stage::Aborted, Some("cancelled")) => {
                let next = self
                    .correction
                    .take()
                    .ok_or("unrequested Claude interruption")?;
                return Ok(vec![self.submit(next)]);
            }
            (Stage::Answered, Some("completed")) => {
                self.stage = Stage::Completed;
                return self.finish();
            }
            _ => return Err("unexpected Claude command state".into()),
        }
        Ok(vec![])
    }

    // If the answer won a race with interrupt, consume both receipts and
    // discard the stale correction without ever sending its text.
    fn finish(&mut self) -> Result<Vec<Event>> {
        if self.stage != Stage::Completed || (self.correction.is_some() && !self.interrupt_ack) {
            return Ok(vec![]);
        }
        let mut events = vec![];
        if self.correction.take().is_some() {
            events.push(Event::Discarded);
        }
        self.stage = Stage::Idle;
        events.push(Event::Answer(std::mem::take(&mut self.evidence.text)));
        Ok(events)
    }

    fn verify(&mut self, v: &Value) -> Result<()> {
        self.evidence
            .event(Harness::Claude, &serde_json::to_vec(v)?);
        if self.evidence.error.is_some() || self.evidence.text.len() > 65536 {
            return Err("unverified Claude response".into());
        }
        Ok(())
    }

    fn stream(&mut self, v: &Value) -> Result<Vec<Event>> {
        let id = v["api_message_id"]
            .as_str()
            .filter(|s| !s.is_empty() && s.len() <= 160)
            .ok_or("missing Claude stream ID")?;
        let e = &v["event"];
        if self.api_id.is_empty() {
            if e["type"] != "message_start"
                || e["message"]["id"] != id
                || e["message"]["role"] != "assistant"
                || e["message"]["model"] != self.model
                || v["user_message_uuid"] != self.current.uuid
            {
                return Err("unverified Claude stream".into());
            }
            self.api_id = id.into();
            return Ok(vec![Event::Preview(String::new())]);
        }
        if id != self.api_id {
            return Err("Claude stream changed".into());
        }
        match e["type"].as_str() {
            Some("content_block_start") => {
                self.text_block = match e["content_block"]["type"].as_str() {
                    Some("text") => Some(e["index"].as_u64().ok_or("missing Claude block index")?),
                    Some("thinking" | "redacted_thinking") => None,
                    _ => return Err("unexpected Claude content or tool".into()),
                };
            }
            Some("content_block_delta") => match e["delta"]["type"].as_str() {
                Some("text_delta")
                    if self.text_block.is_some() && self.text_block == e["index"].as_u64() =>
                {
                    self.preview
                        .push_str(e["delta"]["text"].as_str().ok_or("missing Claude text")?);
                    if self.preview.len() > 65536 {
                        return Err("Claude output exceeded limit".into());
                    }
                    return Ok(vec![Event::Preview(self.preview.clone())]);
                }
                Some("thinking_delta" | "signature_delta") => {}
                _ => return Err("unexpected Claude delta".into()),
            },
            Some("message_delta")
                if e["delta"]["stop_reason"] == "end_turn"
                    || (self.interrupt_ack && e["delta"]["stop_reason"].is_null()) => {}
            Some("content_block_stop" | "message_stop") => self.text_block = None,
            _ => return Err("unexpected Claude stream event".into()),
        }
        Ok(vec![])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn active() -> Adapter {
        Adapter {
            stage: Stage::Delivered,
            session: "s".into(),
            current: Command {
                uuid: "u".into(),
                ..Command::default()
            },
            evidence: Evidence {
                session: Some("s".into()),
                text: "answer".into(),
                ..Evidence::default()
            },
            preview: "answer".into(),
            api_id: "msg".into(),
            ..Adapter::default()
        }
    }

    fn answer() -> Value {
        json!({"type":"result","session_id":"s","user_message_uuid":"u","subtype":"success",
            "stop_reason":"end_turn","terminal_reason":"completed","permission_denials":[],
            "is_error":false,"result":"answer"})
    }

    fn interrupt(a: &mut Adapter) -> Value {
        let actions = a.send("new", "correction", true).unwrap();
        let [Event::Write(call)] = actions.as_slice() else {
            panic!("missing interrupt")
        };
        assert_eq!(call["request"], json!({"subtype":"interrupt"}));
        json!({"type":"control_response","response":{"subtype":"success",
            "request_id":call["request_id"],"response":{"still_queued":[]}}})
    }

    #[test]
    fn completed_turn_wins_either_order_of_interrupt_race() {
        for late in [true, false] {
            let mut a = active();
            let ack = interrupt(&mut a);
            let done = json!({"type":"command_lifecycle","session_id":"s","command_uuid":"u","state":"completed"});
            let (first, last) = if late { (done, ack) } else { (ack, done) };
            assert!(a.receive(answer()).unwrap().is_empty());
            assert!(a.receive(first).unwrap().is_empty());
            assert!(matches!(&a.receive(last).unwrap()[..],
                [Event::Discarded, Event::Answer(text)] if text == "answer"));
        }
    }

    #[test]
    fn interrupt_receipt_alone_cannot_release_the_correction() {
        let mut a = active();
        let ack = interrupt(&mut a);
        assert!(a.receive(ack).unwrap().is_empty());
        assert!(
            a.receive(json!({"type":"command_lifecycle","session_id":"s",
            "command_uuid":"u","state":"cancelled"}))
                .is_err()
        );
        let mut a = active();
        let mut ack = interrupt(&mut a);
        ack["response"]["request_id"] = json!("other");
        assert!(a.receive(ack).is_err());
    }

    #[test]
    fn reject_mismatched_results_and_tool_requests() {
        for (key, value) in [
            ("session_id", json!("other")),
            ("user_message_uuid", json!("other")),
            ("user_message_uuids", json!(["u", "other"])),
            ("result", json!("different")),
            ("permission_denials", json!([{}])),
            ("stop_reason", json!("max_tokens")),
        ] {
            let mut result = answer();
            result[key] = value;
            assert!(active().receive(result).is_err());
        }
        assert!(
            active()
                .receive(json!({"type":"control_request","session_id":"s",
            "request":{"subtype":"can_use_tool"}}))
                .is_err()
        );
    }

    #[test]
    fn no_preview_from_private_or_mislabelled_blocks() {
        let mut a = active();
        let stream = |event: Value| {
            json!({"type":"stream_event","api_message_id":"msg",
            "session_id":"s","event":event})
        };
        for event in [
            json!({"type":"content_block_start","index":1,"content_block":{"type":"thinking"}}),
            json!({"type":"content_block_delta","index":1,"delta":{"type":"thinking_delta","thinking":"private"}}),
        ] {
            assert!(a.receive(stream(event)).unwrap().is_empty());
        }
        assert!(
            a.receive(stream(json!({"type":"content_block_delta","index":1,
            "delta":{"type":"text_delta","text":"private"}})))
                .is_err()
        );
        assert_eq!(a.preview, "answer");
    }
}
