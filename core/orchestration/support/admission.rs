//! Shared fixtures for the admission suite and its scripted worker.
use std::{
    thread,
    time::{Duration, Instant},
};

pub const OWNER: &str = "11111111-2222-4333-8444-555555555555";
pub const LITERAL: &str = "λ \"a b\" & echo expanded > injected & %PATH% $(whoami) \\";

pub fn wait_for(mut check: impl FnMut() -> bool) {
    let start = Instant::now();
    while !check() {
        assert!(start.elapsed() < Duration::from_secs(12), "fixture timeout");
        thread::sleep(Duration::from_millis(15));
    }
}
