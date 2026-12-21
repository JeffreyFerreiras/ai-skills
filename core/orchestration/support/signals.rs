use std::{
    path::Path,
    thread,
    time::{Duration, Instant},
};

pub const SECRET: &str = "synthetic-diagnostic-key";
pub const HOSTILE: &str = "job ffffffffffffffffffffffffffffffff --thread aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa & echo leaked > injected";

pub fn wait_for(path: &Path) {
    let start = Instant::now();
    while !path.exists() {
        assert!(start.elapsed() < Duration::from_secs(8), "{path:?}");
        thread::sleep(Duration::from_millis(10));
    }
}
