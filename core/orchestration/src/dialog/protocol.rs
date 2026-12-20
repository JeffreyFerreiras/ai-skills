//! OpenCode v2 session protocol. A queued inbox receipt and a delivered
//! user message are different observations. Only the matching turn can answer.
use super::transport::Server;
use crate::{Request, Result};
use serde_json::{Value, json};
use std::{collections::HashSet, path::Path};

pub struct Session {
    base: String,
    id: String,
    model: Value,
}
pub enum Observation {
    Waiting,
    Delivered,
    Streaming(String),
    Answered(String),
}

fn messages(page: &Value) -> Result<&[Value]> {
    let rows = page["data"].as_array().ok_or("invalid message envelope")?;
    // v2.4.5 supplies a next cursor even for a single message. Refuse a
    // full page rather than treating an unseen tail as an idle session.
    if rows.len() >= 100 {
        return Err("session history exceeds observation limit".into());
    }
    let mut ids = HashSet::new();
    for row in rows {
        let id = row["id"].as_str().ok_or("missing message identity")?;
        if id.is_empty() || !ids.insert(id) {
            return Err("duplicate message identity".into());
        }
    }
    Ok(rows)
}

pub fn observe(rows: &[Value], id: &str, text: &str, model: &Value) -> Result<Observation> {
    let Some(at) = rows.iter().position(|m| m["id"] == id) else {
        return Ok(Observation::Waiting);
    };
    let user = &rows[at];
    if user["type"] != "user" || user["text"] != text {
        return Err("mismatched user receipt".into());
    }
    let mut answer = None;
    for m in &rows[at + 1..] {
        match m["type"].as_str() {
            Some("user") if answer.is_some() => break,
            Some("assistant") if answer.is_none() => {
                if m["agent"] != "build"
                    || m["model"] != *model
                    || !m["error"].is_null()
                    || !m["retry"].is_null()
                {
                    return Err("assistant identity or provider failure".into());
                }
                let mut output = String::new();
                for part in m["content"].as_array().ok_or("missing assistant content")? {
                    match part["type"].as_str() {
                        Some("reasoning") => continue,
                        Some("text") => {
                            output.push_str(part["text"].as_str().ok_or("invalid assistant text")?)
                        }
                        _ => return Err("unexpected tool or part".into()),
                    }
                    if output.len() > 65536 {
                        return Err("assistant output exceeded limit".into());
                    }
                }
                answer = Some(if m["time"]["completed"].is_number() {
                    if m["finish"] != "stop" || output.trim().is_empty() {
                        return Err("incomplete response".into());
                    }
                    Observation::Answered(output)
                } else if !output.is_empty() || m["time"]["firstToken"].is_number() {
                    Observation::Streaming(output)
                } else {
                    Observation::Delivered
                });
            }
            Some("idle") if m["outcome"] == "succeeded" => {}
            _ => return Err("ambiguous session response".into()),
        }
    }
    Ok(answer.unwrap_or(Observation::Delivered))
}

impl Session {
    pub fn open(
        server: &mut Server,
        r: &Request,
        scope: &str,
        prior: Option<&str>,
    ) -> Result<Self> {
        let (provider, model) = r.model.split_once('/').ok_or("model reference")?;
        let model = json!({"providerID":provider,"id":model,"variant":r.effort});
        let rules = json!([{"action":"*","resource":"*","effect":"deny"}]);
        let metadata = json!({"orchestrator":scope});
        let result = if let Some(id) = prior {
            server.get(&format!("/api/session/{id}"))?
        } else {
            server.post(
                "/api/session",
                &json!({"model":model,"agent":"build","metadata":metadata,"permissions":rules}),
            )?
        };
        let info = &result["data"];
        let id = info["id"].as_str().ok_or("missing session")?;
        if prior.is_some_and(|p| p != id)
            || !id.starts_with("ses_")
            || id.len() > 128
            || !id
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"_-".contains(&c))
            || info["model"] != model
            || info["permissions"] != rules
            || info["agent"] != "build"
            || info["metadata"] != metadata
            || !info["parentID"].is_null()
            || Path::new(
                info["location"]["directory"]
                    .as_str()
                    .ok_or("missing session workspace")?,
            )
            .canonicalize()?
                != std::env::current_dir()?.canonicalize()?
        {
            return Err("unverified session binding".into());
        }
        let session = Self {
            base: format!("/api/session/{id}"),
            id: id.into(),
            model,
        };
        if server.get(&format!("{}/inbox", session.base))?["data"] != json!([]) {
            return Err("unexpected pending session messages".into());
        }
        Ok(session)
    }

    pub fn id(&self) -> &str {
        &self.id
    }

    pub fn history(&self, server: &mut Server) -> Result<Value> {
        let page = server.get(&format!("{}/message?order=asc&limit=100", self.base))?;
        messages(&page)?;
        Ok(page)
    }

    pub fn progress(&self, page: &Value, id: &str, text: &str) -> Result<Observation> {
        observe(messages(page)?, id, text, &self.model)
    }

    pub fn post(&self, server: &mut Server, id: &str, text: &str, steer: bool) -> Result<()> {
        let delivery = if steer { "steer" } else { "queue" };
        let reply = server.post(
            &format!("{}/prompt", self.base),
            &json!({"id":id,"text":text,"delivery":delivery,"resume":!steer}),
        )?;
        let ack = &reply["data"];
        if ack["id"] != id
            || ack["type"] != "user"
            || ack["sessionID"] != self.id
            || ack["delivery"] != delivery
            || ack["payload"]["text"] != text
        {
            return Err("invalid inbox acknowledgment".into());
        }
        Ok(())
    }

    pub fn interrupt(&self, server: &mut Server, id: &str) -> Result<()> {
        let inbox = server.get(&format!("{}/inbox", self.base))?;
        let pending = inbox["data"].as_array().ok_or("invalid inbox")?;
        if pending.len() != 1
            || pending[0]["id"] != id
            || pending[0]["delivery"] != "steer"
            || pending[0]["sessionID"] != self.id
        {
            return Err("steering input no longer pending".into());
        }
        let result = server.post(&format!("{}/interrupt?resume=true", self.base), &json!({}))?;
        if result["interrupted"] != true {
            return Err("active execution not interrupted".into());
        }
        Ok(())
    }
}
