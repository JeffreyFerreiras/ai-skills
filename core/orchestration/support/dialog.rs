use std::time::{SystemTime, UNIX_EPOCH};

pub const OWNER: &str = "11111111-2222-4333-8444-555555555555";
pub const JOB: &str = "11111111111111111111111111111111";
pub const STEER: &str = "22222222222222222222222222222222";
pub const FOLLOW: &str = "33333333333333333333333333333333";
pub const NEXT: &str = "55555555555555555555555555555555";
pub const SESSION: &str = "ses_fixture";
pub const REDIRECT: &str = "Change direction\n新しい方針 🐈";
pub const HISTORY: &str = "worker.json";

pub fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as u64
}

