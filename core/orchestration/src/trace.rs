//! Opt-in, process-local QPC observations for the foreground acceptance driver.
//! Only milestone names and ticks are retained. No file writes or worker data.
use serde_json::Value;
use std::{
    collections::BTreeMap,
    sync::{Mutex, OnceLock},
};
use windows_sys::Win32::System::Performance::QueryPerformanceCounter;

static TIMES: OnceLock<Option<Mutex<BTreeMap<&'static str, i64>>>> = OnceLock::new();

pub fn mark(name: &'static str) {
    let Some(times) = TIMES.get_or_init(|| {
        (std::env::var("ORCHESTRATOR_TIMING").as_deref() == Ok("1")).then(Mutex::default)
    }) else {
        return;
    };
    let mut n = 0;
    if unsafe { QueryPerformanceCounter(&mut n) } != 0
        && let Ok(mut map) = times.lock()
    {
        map.entry(name).or_insert(n);
    }
}
pub fn attach(mut report: Value) -> Value {
    if let Some(Some(times)) = TIMES.get()
        && let Ok(map) = times.lock()
    {
        report["timing"] = serde_json::json!(*map);
    }
    report
}
