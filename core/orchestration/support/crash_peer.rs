#[path = "crash.rs"]
mod common;

use common::{JOB, OWNER};
use serde_json::json;
use std::{
    env, fs,
    io::Write,
    process::{self, Command},
    thread,
    time::Duration,
};

fn started(role: &str) {
    let mut file = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(role)
        .unwrap();
    writeln!(file, "{}", process::id()).unwrap();
}

fn run(args: &[String]) {
    started("worker");
    if args.last().unwrap() == "hang" {
        Command::new(env::current_exe().unwrap())
            .arg("descendant")
            .spawn()
            .unwrap()
            .wait()
            .unwrap();
        return;
    }
    println!("{}", json!({"type":"step_start","sessionID":"session"}));
    println!("{}", json!({"type":"text","part":{"text":"verified"}}));
    println!("{}", json!({"type":"step_finish","part":{"reason":"stop"}}));
}

fn queue(args: &[String]) {
    assert_eq!(args[2], OWNER);
    assert!(args[4].contains(JOB));
    started("queue");
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("run") => return run(&args),
        Some("descendant") => started("descendant"),
        Some("queue") => queue(&args),
        _ => return,
    }
    // Bound fixture lifetime even if the engine fails to contain the tree.
    thread::sleep(Duration::from_secs(30));
}
