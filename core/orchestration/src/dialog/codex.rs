//! Codex app-server v2 over private stdio. A steer keeps the active turn
//! ID. Only the matching user item proves which instruction was delivered.
use super::stdio::{Event, Wire, uuid};
use crate::{Request, Result, harness::Launch};
use serde_json::{Value, json};
use std::{collections::HashSet, env};

const VERSION: &str = "0.174.0";

pub struct Adapter {
    model: String,
    effort: String,
    provider: String,
    thread: Option<String>,
    serial: u64,
    pending: Option<&'static str>,
    user: Option<Input>,
    turn: Option<String>,
    seen: HashSet<String>,
    reply: Reply,
    // A turn can complete just before the app server rejects a stale steer.
    raced: Option<String>,
}

struct Input {
    id: String,
    text: String,
    steer: bool,
}

#[derive(Default)]
struct Reply {
    id: String,
    preview: String,
    answer: Option<String>,
}

fn identity(value: &Value) -> Result<&str> {
    value
        .as_str()
        .filter(|s| uuid(s))
        .ok_or_else(|| "invalid Codex identity".into())
}

impl Wire for Adapter {
    fn open(r: &Request, prior: Option<&str>) -> Result<(Self, Launch)> {
        if !matches!(r.effort.as_str(), "low" | "medium" | "high" | "xhigh")
            || prior.is_some_and(|id| !uuid(id))
        {
            return Err("unsupported Codex dialog configuration".into());
        }
        let mut args = [
            "--no-daemon",
            "app-server",
            "--stdio",
            "-c",
            "web_search=disabled",
        ]
        .map(String::from)
        .to_vec();
        for feature in [
            "shell_tool",
            "multi_agent",
            "multi_agent_v2",
            "apps",
            "plugins",
            "hooks",
            "image_generation",
            "code_mode",
            "code_mode_host",
            "browser_use",
            "computer_use",
            "view_image",
            "goals",
            "default_mode_request_user_input",
        ] {
            args.extend(["--disable".into(), feature.into()]);
        }
        Ok((
            Self {
                model: r.model.clone(),
                effort: r.effort.clone(),
                provider: String::new(),
                thread: prior.map(str::to_owned),
                serial: 0,
                pending: None,
                user: None,
                turn: None,
                seen: HashSet::new(),
                reply: Reply::default(),
                raced: None,
            },
            Launch {
                args,
                input: vec![],
                env: vec![],
            },
        ))
    }

    fn begin(&mut self) -> Result<Vec<Event>> {
        Ok(vec![self.request(
            "initialize",
            json!({
                "clientInfo":{"name":"orchestrator","version":env!("CARGO_PKG_VERSION")}
            }),
        )])
    }

    fn send(&mut self, id: &str, text: &str, steer: bool) -> Result<Vec<Event>> {
        if self.pending.is_some()
            || self.user.is_some()
            || self.thread.is_none()
            || self.turn.is_some() != steer
        {
            return Err("invalid Codex input order".into());
        }
        self.user = Some(Input {
            id: id.into(),
            text: text.into(),
            steer,
        });
        let mut params = json!({"threadId":self.thread,"clientUserMessageId":id,
            "input":[{"type":"text","text":text,"text_elements":[]}]});
        let method = if steer {
            params["expectedTurnId"] = json!(self.turn);
            "turn/steer"
        } else {
            params["model"] = json!(self.model);
            params["effort"] = json!(self.effort);
            "turn/start"
        };
        Ok(vec![self.request(method, params)])
    }

    fn receive(&mut self, msg: Value) -> Result<Vec<Event>> {
        if let Some(method) = msg["method"].as_str() {
            if msg.get("id").is_some() || msg.get("result").is_some() || msg.get("error").is_some()
            {
                return Err("unexpected Codex server request".into());
            }
            return self.notice(method, &msg["params"]);
        }
        if msg["id"] != self.serial || msg.get("method").is_some() {
            return Err("unexpected Codex RPC identity".into());
        }
        let method = self.pending.take().ok_or("unsolicited Codex response")?;
        if let Some(error) = msg.get("error") {
            if method == "turn/steer"
                && msg.get("result").is_none()
                && error["code"] == -32600
                && error["message"] == "no active turn to steer"
            {
                self.user = None;
                let mut events = vec![Event::Discarded];
                if let Some(answer) = self.raced.take() {
                    events.push(Event::Answer(answer));
                }
                return Ok(events);
            }
            return Err("Codex RPC failed".into());
        }
        self.response(method, &msg["result"])
    }
}

impl Adapter {
    fn request(&mut self, method: &'static str, params: Value) -> Event {
        self.serial += 1;
        self.pending = Some(method);
        Event::Write(json!({"id":self.serial,"method":method,"params":params}))
    }

    fn response(&mut self, method: &str, r: &Value) -> Result<Vec<Event>> {
        match method {
            "initialize" => {
                let expected = format!("orchestrator/{VERSION} ");
                if !r["userAgent"]
                    .as_str()
                    .is_some_and(|s| s.starts_with(&expected))
                {
                    return Err("unexpected Codex version".into());
                }
                Ok(vec![
                    Event::Write(json!({"method":"initialized","params":{}})),
                    self.request("config/read", json!({"cwd":env::current_dir()?})),
                ])
            }
            "config/read" => {
                // An empty map merges with configured MCP servers. Override
                // each name, without retaining or echoing any settings.
                let config = &r["config"];
                let mut disabled = json!({});
                for name in config["mcp_servers"]
                    .as_object()
                    .ok_or("missing Codex MCP settings")?
                    .keys()
                {
                    disabled[name] = json!({"enabled":false});
                }
                self.provider = match &config["model_provider"] {
                    Value::Null => "openai".into(),
                    Value::String(name) if !name.is_empty() => name.clone(),
                    _ => return Err("invalid Codex provider".into()),
                };
                let mut params = json!({
                    "model":self.model,"modelProvider":self.provider,"cwd":env::current_dir()?,
                    "config":{"model_reasoning_effort":self.effort,"mcp_servers":disabled},
                    "approvalPolicy":"never","approvalsReviewer":"user","sandbox":"read-only",
                    "developerInstructions":"Answer in plain text. Do not use tools. If more information is needed, reply with BLOCKED: and your question."
                });
                let method = if let Some(thread) = &self.thread {
                    params["threadId"] = json!(thread);
                    params["excludeTurns"] = json!(true);
                    "thread/resume"
                } else {
                    "thread/start"
                };
                Ok(vec![self.request(method, params)])
            }
            "thread/start" | "thread/resume" => {
                let t = &r["thread"];
                let id = identity(&t["id"])?;
                let cwd = json!(env::current_dir()?);
                if self.thread.as_deref().is_some_and(|prior| prior != id)
                    || t["cliVersion"] != VERSION
                    || t["ephemeral"] != false
                    || !t["parentThreadId"].is_null()
                    || !t["forkedFromId"].is_null()
                    || t["status"]["type"] != "idle"
                    || t["turns"] != json!([])
                    || r["approvalPolicy"] != "never"
                    || r["approvalsReviewer"] != "user"
                    || r["sandbox"]["type"] != "readOnly"
                    || r["sandbox"]["networkAccess"] != false
                    || [r, t].iter().any(|v| {
                        v["model"] != self.model
                            || v["modelProvider"] != self.provider
                            || v["reasoningEffort"] != self.effort
                            || v["cwd"] != cwd
                    })
                {
                    return Err("unverified Codex thread".into());
                }
                self.thread = Some(id.into());
                Ok(vec![Event::Ready(id.into())])
            }
            "turn/start" => {
                let turn = &r["turn"];
                let id = identity(&turn["id"])?;
                if turn["status"] != "inProgress"
                    || !turn["error"].is_null()
                    || !self.seen.insert(id.into())
                {
                    return Err("unexpected Codex turn".into());
                }
                self.turn = Some(id.into());
                Ok(vec![Event::Accepted])
            }
            "turn/steer" if self.turn.as_ref().is_some_and(|id| r["turnId"] == *id) => {
                // Await the userMessage echo before replacing the old reply.
                Ok(vec![])
            }
            _ => Err("invalid Codex response".into()),
        }
    }

    fn notice(&mut self, method: &str, p: &Value) -> Result<Vec<Event>> {
        if !p.is_object()
            || (p.get("threadId").is_some() && p["threadId"].as_str() != self.thread.as_deref())
        {
            return Err("unexpected Codex thread".into());
        }
        match method {
            "configWarning"
            | "warning"
            | "remoteControl/status/changed"
            | "account/rateLimits/updated"
            | "thread/status/changed"
            | "thread/tokenUsage/updated"
            | "thread/name/updated"
            | "thread/goal/cleared"
            | "thread/readState/changed" => return Ok(vec![]),
            "thread/started" if p["thread"]["id"].as_str() == self.thread.as_deref() => {
                return Ok(vec![]);
            }
            _ => {}
        }
        let turn = self.turn.as_deref().ok_or("no active Codex turn")?;
        let id = if method.starts_with("item/") || method == "error" {
            &p["turnId"]
        } else {
            &p["turn"]["id"]
        };
        if p["threadId"].as_str() != self.thread.as_deref() || id != turn {
            return Err("mismatched Codex turn".into());
        }
        match method {
            "error" if p["willRetry"] == false && p["error"].is_object() => {
                Ok(vec![Event::Failed("Codex provider error")])
            }
            "turn/started" if p["turn"]["status"] == "inProgress" => Ok(vec![]),
            "turn/completed" => self.finish(&p["turn"]),
            "item/started" | "item/completed" => self.item(&p["item"], method == "item/completed"),
            "item/agentMessage/delta"
                if !self.reply.id.is_empty()
                    && p["itemId"] == self.reply.id
                    && self.reply.answer.is_none() =>
            {
                let delta = p["delta"].as_str().ok_or("invalid Codex delta")?;
                if self.reply.preview.len() + delta.len() > 65536 {
                    return Err("Codex output exceeded limit".into());
                }
                self.reply.preview.push_str(delta);
                Ok(vec![Event::Preview(self.reply.preview.clone())])
            }
            "item/reasoning/summaryTextDelta"
            | "item/reasoning/summaryPartAdded"
            | "item/reasoning/textDelta" => Ok(vec![]),
            _ => Err("unexpected Codex event".into()),
        }
    }

    fn item(&mut self, item: &Value, done: bool) -> Result<Vec<Event>> {
        let id = item["id"]
            .as_str()
            .filter(|s| !s.is_empty())
            .ok_or("missing Codex item ID")?;
        match item["type"].as_str() {
            Some("userMessage") => {
                let user = self.user.as_ref().ok_or("unsolicited Codex input")?;
                if self.pending.is_some()
                    || item["clientId"] != user.id
                    || item["content"]
                        != json!([{"type":"text","text":user.text,"text_elements":[]}])
                {
                    return Err("mismatched Codex receipt".into());
                }
                if done {
                    let event = if user.steer {
                        Event::Steered
                    } else {
                        Event::Delivered
                    };
                    self.user = None;
                    self.reply = Reply::default();
                    return Ok(vec![event]);
                }
            }
            Some("reasoning") => {}
            Some("agentMessage")
                if item["phase"].is_null()
                    || item["phase"] == "final_answer"
                    || item["phase"] == "commentary" =>
            {
                if self.user.as_ref().is_some_and(|u| !u.steer)
                    || self.reply.answer.is_some()
                    || !item["moderation"].is_null()
                    || !item["delivery"].is_null()
                {
                    return Err("ambiguous Codex message".into());
                }
                if !done && self.reply.id.is_empty() {
                    self.reply.id = id.into();
                } else if done && self.reply.id == id {
                    if item["phase"] == "commentary" {
                        self.reply = Reply::default();
                    } else {
                        let text = item["text"]
                            .as_str()
                            .filter(|s| !s.trim().is_empty() && s.len() <= 65536)
                            .ok_or("invalid Codex answer")?;
                        self.reply.answer = Some(text.into());
                    }
                } else {
                    return Err("mismatched Codex item".into());
                }
            }
            _ => return Err("unexpected Codex tool or item".into()),
        }
        Ok(vec![])
    }

    fn finish(&mut self, turn: &Value) -> Result<Vec<Event>> {
        self.turn = None;
        if turn["status"] == "failed" {
            return Ok(vec![Event::Failed("Codex turn failed")]);
        }
        let answer = self.reply.answer.take().ok_or("missing Codex answer")?;
        let items = turn["items"].as_array().ok_or("missing Codex summary")?;
        if turn["status"] != "completed"
            || !turn["error"].is_null()
            || items.len() != 1
            || items[0]["type"] != "agentMessage"
            || items[0]["id"] != self.reply.id
            || items[0]["text"] != answer
        {
            return Err("incomplete Codex turn".into());
        }
        if self.pending == Some("turn/steer") {
            self.raced = Some(answer);
            Ok(vec![])
        } else if self.user.is_some() {
            Err("missing Codex user receipt".into())
        } else {
            Ok(vec![Event::Answer(answer)])
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SESSION: &str = "11111111-1111-4111-8111-111111111111";
    const TURN: &str = "22222222-2222-4222-8222-222222222222";

    fn adapter() -> Result<Adapter> {
        let request = serde_json::from_value(json!({
            "harness":"codex","job":"a".repeat(32),"model":"gpt-5.4","effort":"high",
            "program":"codex.exe","deadline_ms":1000,"prompt":"initial","interactive":true
        }))?;
        Ok(Adapter::open(&request, Some(SESSION))?.0)
    }

    #[test]
    fn resume_disables_configured_servers_without_echoing_credentials() -> Result<()> {
        let mut a = adapter()?;
        a.begin()?;
        a.receive(
            json!({"id":1,"result":{"userAgent":format!("orchestrator/{VERSION} (Windows)")}}),
        )?;
        let events = a.receive(json!({"id":2,"result":{"config":{"model_provider":"local",
            "mcp_servers":{"demo":{"env":{"key":"sensitive"}}}}}}))?;
        let [Event::Write(call)] = &events[..] else {
            panic!()
        };
        assert_eq!(call["method"], "thread/resume");
        assert_eq!(call["params"]["threadId"], SESSION);
        assert_eq!(call["params"]["modelProvider"], "local");
        assert_eq!(
            call["params"]["config"]["mcp_servers"],
            json!({"demo":{"enabled":false}})
        );
        assert!(
            a.receive(json!({"id":3,"method":"item/commandExecution/requestApproval","params":{}}))
                .is_err()
        );
        Ok(())
    }

    #[test]
    fn steer_needs_turn_ack_and_exact_user_echo_before_replacing_old_stream() -> Result<()> {
        let mut a = adapter()?;
        a.turn = Some(TURN.into());
        a.reply.id = "old".into();
        let id = "b".repeat(32);
        let events = a.send(&id, "corrected", true)?;
        let [Event::Write(call)] = &events[..] else {
            panic!()
        };
        assert_eq!(call["method"], "turn/steer");
        assert_eq!(call["params"]["expectedTurnId"], TURN);
        assert!(
            a.receive(json!({"id":1,"result":{"turnId":TURN}}))?
                .is_empty()
        );
        let mut item = json!({"type":"userMessage","id":"new","clientId":id,
            "content":[{"type":"text","text":"wrong","text_elements":[]}]});
        assert!(a.item(&item, true).is_err());
        item["content"] = call["params"]["input"].clone();
        assert!(matches!(&a.item(&item, true)?[..], [Event::Steered]));
        assert!(
            a.item(
                &json!({"type":"agentMessage","id":"old","text":"obsolete"}),
                true
            )
            .is_err()
        );
        assert!(
            a.item(&json!({"type":"commandExecution","id":"tool"}), false)
                .is_err()
        );
        Ok(())
    }

    #[test]
    fn stale_steering_ack_after_completion_preserves_original_answer() -> Result<()> {
        let mut a = adapter()?;
        a.turn = Some(TURN.into());
        a.send(&"b".repeat(32), "too late", true)?;
        let message = json!({"type":"agentMessage","id":"old","text":"original"});
        a.item(&message, false)?;
        a.item(&message, true)?;
        let done = json!({"method":"turn/completed","params":{"threadId":SESSION,
            "turn":{"id":TURN,"status":"completed","items":[message]}}});
        assert!(a.receive(done)?.is_empty());
        let events =
            a.receive(json!({"id":1,"error":{"code":-32600,"message":"no active turn to steer"}}))?;
        assert!(matches!(&events[..], [Event::Discarded, Event::Answer(s)] if s == "original"));
        assert!(a.send(&"c".repeat(32), "stale", true).is_err());
        Ok(())
    }
}
