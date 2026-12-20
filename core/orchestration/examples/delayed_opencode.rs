//! Opt-in idle-delivery probe. Delay the real worker without changing its output.
//! Use only as a worker program with a trusted absolute local OpenCode executable.
use std::{env, path::PathBuf, process::Command, thread, time::Duration};

fn main() {
    let client =
        PathBuf::from(env::var_os("PROBE_OPENCODE_EXE").expect("missing PROBE_OPENCODE_EXE"));
    let delay: u64 = env::var("PROBE_DELAY_SECONDS")
        .expect("missing delay")
        .parse()
        .expect("invalid delay");
    let args: Vec<String> = env::args().skip(1).collect();
    assert!(
        client.is_absolute()
            && client.is_file()
            && client
                .file_name()
                .unwrap()
                .eq_ignore_ascii_case("opencode.exe")
    );
    assert!((1..=100).contains(&delay));
    assert!(args.starts_with(&["run".into(), "--standalone".into()]));
    assert_eq!(
        env::var("OPENCODE_CONFIG_CONTENT").as_deref(),
        Ok(r#"{"permission":{"*":"deny"}}"#)
    );
    thread::sleep(Duration::from_secs(delay));
    let status = Command::new(client)
        .args(args)
        .env_remove("PROBE_OPENCODE_EXE")
        .env_remove("PROBE_DELAY_SECONDS")
        .status()
        .expect("could not launch OpenCode");
    std::process::exit(status.code().unwrap_or(1));
}
