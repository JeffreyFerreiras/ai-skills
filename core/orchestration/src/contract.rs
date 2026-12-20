use crate::harness::Harness;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::path::PathBuf;

static CEILING: std::sync::OnceLock<i64> = std::sync::OnceLock::new();

pub fn valid_id(id: &str) -> bool {
    id.len() == 32
        && id
            .bytes()
            .all(|x| x.is_ascii_hexdigit() && !x.is_ascii_uppercase())
}

pub fn dispatch_limit() -> i64 {
    CEILING.get().copied().unwrap_or(i64::MAX)
}

#[derive(Clone, Copy, Default, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum JobClass {
    #[default]
    Routine,
    Complex,
    Difficult,
}
impl JobClass {
    pub fn limit(self) -> i64 {
        match self {
            Self::Routine => 150_000,
            Self::Complex => 180_000,
            Self::Difficult => 480_000,
        }
    }
    fn routine(&self) -> bool {
        *self == Self::Routine
    }
}

pub fn start_budget(
    utc: i64,
    tick: i64,
    deadline: i64,
    parent: Option<i64>,
    class: JobClass,
) -> crate::Result<()> {
    let remaining = deadline.saturating_sub(utc);
    if !(1..=class.limit()).contains(&remaining) {
        return Err("invalid_deadline: expired or invalid deadline".into());
    }
    let limit = (tick + remaining).min(parent.unwrap_or(i64::MAX));
    if monotonic() >= limit {
        return Err("invalid_deadline: expired dispatch deadline".into());
    }
    CEILING.set(limit).map_err(|_| "duplicate dispatch".into())
}

pub fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

pub fn monotonic() -> i64 {
    // Boot-relative, so separate supervisors can enforce the same retry horizon.
    use windows_sys::Win32::System::Performance::{
        QueryPerformanceCounter, QueryPerformanceFrequency,
    };
    let (mut tick, mut hz) = (0, 0);
    // Available on all supported Windows versions. Avoid GetTickCount64's
    // 10–16 ms quantization when recording short absolute deadlines.
    unsafe {
        assert_ne!(QueryPerformanceCounter(&mut tick), 0);
        assert_ne!(QueryPerformanceFrequency(&mut hz), 0);
    }
    (i128::from(tick) * 1000 / i128::from(hz)) as i64
}

fn default_cap() -> u32 {
    4
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub job: String,
    #[serde(default, skip_serializing_if = "JobClass::routine")]
    pub job_class: JobClass,
    pub harness: Harness,
    pub program: PathBuf,
    pub model: String,
    pub effort: String,
    pub deadline_ms: i64,
    pub prompt: String,
    #[serde(default)]
    pub notify: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub interactive: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub continue_from: Option<String>,
    #[serde(default = "default_cap")]
    pub concurrency: u32,
    #[serde(default)]
    pub writes: Vec<PathBuf>,
    #[serde(default)]
    pub retry_of: Option<String>,
    #[serde(default)]
    pub no_effects: bool,
}
