//! A07/A08. Each test runs one boundary scenario in its own workspace against
//! a supervisor compiled with a test clock and an instrumented Windows Tree,
//! never sets the OS clock and never injects code or flags into the shipped
//! executable. The scenario itself runs in boundaries-peer so its clock offset
//! and working folder stay private to the scenario.
#[path = "../support/boundaries.rs"]
mod common;

use common::{
    AFTER_RESUME, BACKWARD, CANCEL_BEFORE_RESUME, CREATE_ERROR, FORWARD, LATE, ORDER_ROLE,
    RESUME_ERROR, UNCONFIRMED, WHILE_SUSPENDED,
};
use std::{
    process::Command,
    sync::{Mutex, MutexGuard},
};

static SERIAL: Mutex<()> = Mutex::new(());

fn serial() -> MutexGuard<'static, ()> {
    SERIAL.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

fn scenario(case: &str) {
    let _serial = serial();
    let folder = tempfile::tempdir().unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_boundaries-peer"))
        .arg(case)
        .current_dir(folder.path())
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{case}: {}",
        String::from_utf8_lossy(&output.stderr)
    );
}

#[test]
fn step_completion_rejects_trailing_text_and_foreign_roles() {
    scenario(ORDER_ROLE);
}

#[test]
fn create_failure_settles_unknown_without_starting_worker() {
    scenario(CREATE_ERROR);
}

#[test]
fn resume_failure_settles_unknown_without_starting_worker() {
    scenario(RESUME_ERROR);
}

#[test]
fn resume_error_after_launch_settles_unknown() {
    scenario(AFTER_RESUME);
}

#[test]
fn unconfirmed_exit_settles_unknown() {
    scenario(UNCONFIRMED);
}

#[test]
fn cancel_before_resume_settles_cancelled_and_is_idempotent() {
    scenario(CANCEL_BEFORE_RESUME);
}

#[test]
fn deadline_passed_while_suspended_times_out_without_worker() {
    scenario(WHILE_SUSPENDED);
}

#[test]
fn clock_forward_past_deadline_times_out_without_waiting() {
    scenario(FORWARD);
}

#[test]
fn clock_backward_keeps_timeout_on_monotonic_deadline() {
    scenario(BACKWARD);
}

#[test]
fn late_worker_output_after_deadline_is_recorded() {
    scenario(LATE);
}
