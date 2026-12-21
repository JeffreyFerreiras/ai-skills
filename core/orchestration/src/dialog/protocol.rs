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

#[cfg(test)]
mod tests {
    use super::*;

    fn model() -> Value {
        json!({"providerID":"opencode-go","id":"glm-5.4","variant":"max"})
    }

    fn user(text: &str) -> Value {
        json!({"id":"msg_1","type":"user","text":text})
    }

    fn assistant(text: &str, completed: bool) -> Value {
        let mut row = json!({
            "id":"msg_2","type":"assistant","agent":"build","model":model(),
            "content":[{"type":"reasoning","text":"private"},{"type":"text","text":text}],
            "time":{}
        });
        if completed {
            row["time"]["completed"] = json!(1);
            row["finish"] = json!("stop");
        }
        row
    }

    #[test]
    fn observe_waits_for_the_user_receipt_then_reports_delivery() {
        assert!(matches!(
            observe(&[], "msg_1", "start", &model()).unwrap(),
            Observation::Waiting
        ));
        assert!(matches!(
            observe(&[user("start")], "msg_1", "start", &model()).unwrap(),
            Observation::Delivered
        ));
    }

    #[test]
    fn observe_rejects_a_mismatched_user_receipt() {
        assert!(observe(&[user("other")], "msg_1", "start", &model()).is_err());
        let mut not_user = user("start");
        not_user["type"] = json!("assistant");
        assert!(observe(&[not_user], "msg_1", "start", &model()).is_err());
    }

    #[test]
    fn observe_streams_then_answers_with_joined_text() {
        let streaming = [user("start"), assistant("par", false)];
        assert!(matches!(
            observe(&streaming, "msg_1", "start", &model()).unwrap(),
            Observation::Streaming(text) if text == "par"
        ));
        let answered = [
            user("start"),
            assistant("full answer", true),
            json!({"type":"user","text":"next"}),
        ];
        assert!(matches!(
            observe(&answered, "msg_1", "start", &model()).unwrap(),
            Observation::Answered(text) if text == "full answer"
        ));
    }

    #[test]
    fn observe_rejects_wrong_model_tool_parts_and_unfinished_answers() {
        let wrong_model = {
            let mut row = assistant("x", true);
            row["model"] = json!("other");
            vec![user("start"), row]
        };
        assert!(observe(&wrong_model, "msg_1", "start", &model()).is_err());

        let tool_part = {
            let mut row = assistant("x", true);
            row["content"] = json!([{"type":"tool","text":"x"}]);
            vec![user("start"), row]
        };
        assert!(observe(&tool_part, "msg_1", "start", &model()).is_err());

        let unfinished = {
            let mut row = assistant("x", true);
            row["finish"] = json!("length");
            vec![user("start"), row]
        };
        assert!(observe(&unfinished, "msg_1", "start", &model()).is_err());
    }

    #[test]
    fn messages_requires_a_bounded_list_of_unique_identities() {
        let page = json!({"data":[{"id":"a"},{"id":"b"}]});
        assert_eq!(messages(&page).unwrap().len(), 2);
        assert!(messages(&json!({"data":{}})).is_err());
        assert!(messages(&json!({"data":[{"id":"a"},{"id":"a"}]})).is_err());
        assert!(messages(&json!({"data":[{"id":""}]})).is_err());
        assert!(messages(&json!({"data":[{}]})).is_err());
        let hundred: Vec<Value> = (0..100).map(|n| json!({"id":n.to_string()})).collect();
        assert!(messages(&json!({"data":hundred})).is_err());
    }
}
