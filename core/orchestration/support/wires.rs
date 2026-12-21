pub const OWNER: &str = "11111111-2222-4333-8444-555555555555";
#[allow(dead_code)]
pub const SESSION: &str = "ffffffff-1111-4222-8333-444444444444";
pub const SONNET: &str = "claude-sonnet-4-6";
pub type Exchange = (&'static str, &'static str);
pub const START: Exchange = ("start", "partial original");
pub const REDIRECT: Exchange = ("change direction\n新しい方針 🐈", "redirected");
pub const SUMMARY: Exchange = ("then summarize", "summary");
pub const RESUME: Exchange = ("continue", "continued");
