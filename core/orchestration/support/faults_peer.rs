#[path = "faults.rs"]
mod common;

use common::{JOB, OWNER};
use serde_json::json;
use std::{
    env, fs,
    io::Write,
    process::{self, Command},
    thread,
    time::{Duration, Instant},
};

fn mark(name: &str) {
    let mut f = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(name)
        .unwrap();
    writeln!(f, "{}", process::id()).unwrap();
}

fn fixture(args: &[String]) {
    match args[0].as_str() {
        "control" => mark("control"),
        "queue" => {
            assert_eq!(args[2], OWNER);
            assert!(args[4].contains(JOB));
            if args[4].contains("timed-out") {
                mark("timeout-notice");
                return;
            }
            assert!(args[4].contains("blocked"));
            mark("callback");
        }
        "descendant" => {
            let mut stderr = std::io::stderr().lock();
            let chunk = [b'x'; 65536];
            for _ in 0..160 {
                stderr.write_all(&chunk).unwrap();
            }
            mark("flooded");
            let start = Instant::now();
            while start.elapsed() < Duration::from_secs(10) {
                stderr.write_all(&chunk).unwrap();
                thread::sleep(Duration::from_millis(5));
            }
            return;
        }
        "run" => {
            mark("worker");
            println!("{}", json!({"type":"step_start","sessionID":"private"}));
            match args.last().unwrap().as_str() {
                "hang" => {
                    let mut child = Command::new(env::current_exe().unwrap())
                        .arg("descendant")
                        .spawn()
                        .unwrap();
                    println!(
                        "{}",
                        json!({"type":"text","part":{"text":"BLOCKED: waiting"}})
                    );
                    child.wait().unwrap();
                    return;
                }
                "unavailable" => println!(
                    "{}",
                    json!({"type":"error","error":{"name":"APIError","data":{"statusCode":503,"isRetryable":true}}})
                ),
                "finish" => {}
                _ => unreachable!(),
            }
            println!("{}", json!({"type":"text","part":{"text":"answer"}}));
            println!("{}", json!({"type":"step_finish","part":{"reason":"stop"}}));
            return;
        }
        _ => unreachable!(),
    }
    thread::sleep(Duration::from_secs(30));
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    if !args.is_empty() {
        fixture(&args);
    }
}
