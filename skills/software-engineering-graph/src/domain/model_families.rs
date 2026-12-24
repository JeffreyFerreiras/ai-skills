use super::{hosts, DomainResult};
use crate::compat::{loads_value, Value};
use std::path::PathBuf;

pub const EFFORTS: &[&str] = &["low", "medium", "high", "xhigh", "max", "ultra"];
const INVALID: &str = "Invalid Codex model catalog. Refresh the Codex model catalog.";

fn parse(name: &str) -> Option<(&str, &str)> {
    let (version, family) = name.strip_prefix("gpt-")?.rsplit_once('-')?;
    (matches!(family, "sol" | "astra")
        && version
            .split('.')
            .all(|s| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit())))
    .then_some((version, family))
}

pub fn native(name: &str) -> bool {
    parse(name).is_some()
}

pub fn reported_claude(name: &str) -> bool {
    ["claude-opus-", "claude-sonnet-", "claude-fable-"]
        .iter()
        .any(|prefix| {
            name.strip_prefix(prefix).is_some_and(|version| {
                version
                    .split('-')
                    .all(|s| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit()))
            })
        })
}

pub fn latest(options: &hosts::Options, family: &str, effort: &str) -> DomainResult<String> {
    options
        .iter()
        .filter_map(|(name, levels)| {
            let (version, kind) = parse(name)?;
            if kind != family || !levels.contains(&effort) {
                return None;
            }
            // Compare numeric components without overflowing fixed-width integers.
            let key = version
                .split('.')
                .map(|s| {
                    let digits = s.trim_start_matches('0');
                    (digits.len(), digits)
                })
                .collect::<Vec<_>>();
            Some((key, name))
        })
        .max()
        .map(|(_, name)| name.clone())
        .ok_or_else(|| {
            format!("No visible {family} model supports {effort}. Refresh the Codex model catalog.")
        })
}

fn cached() -> DomainResult<Option<Value>> {
    let home = std::env::var_os("CODEX_HOME")
        .filter(|s| !s.is_empty())
        .map(PathBuf::from)
        .or_else(|| std::env::home_dir().map(|p| p.join(".codex")))
        .ok_or(INVALID)?;
    let bytes = match std::fs::read(home.join("models_cache.json")) {
        Ok(bytes) => bytes,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(_) => return Err(INVALID.into()),
    };
    let data = loads_value(&Value::Bytes(bytes)).map_err(|_| INVALID)?;
    let mut result = Value::Object(vec![]);
    for row in data.get("models").and_then(Value::as_list).ok_or(INVALID)? {
        let Some(name) = row.get("slug").and_then(Value::text) else {
            continue;
        };
        if !native(&name) || !row["visibility"].is_text("list") {
            continue;
        }
        if let Some(levels) = row
            .get("supported_reasoning_levels")
            .and_then(Value::as_list)
        {
            result.set(
                &name,
                Value::list(levels.iter().filter_map(|v| v.get("effort").cloned())),
            );
        }
    }
    Ok(Some(result))
}

pub fn options(host: &str, snapshot: Option<&Value>) -> DomainResult<hosts::Options> {
    let mut result = hosts::model_options(host, Some(10))?;
    let cache;
    let source = if let Some(saved) = snapshot {
        saved
    } else {
        cache = cached()?;
        let Some(ref visible) = cache else {
            for name in ["gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.3-astra"] {
                result.insert(name.into(), EFFORTS.to_vec());
            }
            return Ok(result);
        };
        visible
    };
    result.retain(|name, _| !native(name));
    for (name, levels) in source.as_object().ok_or("MODEL_OPTIONS_INVALID")? {
        let Ok(name) = name.utf8() else { continue };
        if native(&name) && !hosts::is_retired_model(&name) {
            let levels = levels.as_list().ok_or("MODEL_OPTIONS_INVALID")?;
            result.insert(
                name,
                EFFORTS
                    .iter()
                    .copied()
                    .filter(|effort| levels.iter().any(|v| v.is_text(effort)))
                    .collect(),
            );
        }
    }
    Ok(result)
}
