//! Compute descriptive statistics without dropping failed trials.
use serde_json::Value;
use std::{collections::HashSet, env, fs};

fn metric(rows: &[&Value], field: &str, scale: f64) -> String {
    let mut v = rows
        .iter()
        .filter_map(|row| row[field].as_f64())
        .map(|x| x / scale)
        .collect::<Vec<_>>();
    if v.is_empty() {
        return "—".into();
    }
    v.sort_by(f64::total_cmp);
    let n = v.len();
    let median = (v[(n - 1) / 2] + v[n / 2]) / 2.;
    let p95 = v[(n * 95).div_ceil(100) - 1];
    let suffix = if n == rows.len() {
        String::new()
    } else {
        format!(" ({n})")
    };
    format!("{median:.1}/{p95:.1}{suffix}")
}
// Require a complete measurement set for the release comparison. The earlier
// informational format remains readable without --gate.
fn gate(rows: &[Value]) -> Result<(), String> {
    for row in rows {
        let label = format!("{}/{}/{}", row["backend"], row["case"], row["round"]);
        for key in [
            "cpu_ms",
            "peak_ws_bytes",
            "processes",
            "launch_ms",
            "retained_bytes",
            "callback_ms",
        ] {
            if !row[key].as_f64().is_some_and(|x| x > 0.) {
                return Err(format!("{label} missing or invalid {key}"));
            }
        }
        if row["notices"] != 1 || row["active_end"] != 0 || row["receipt"] != "accepted" {
            return Err(format!("{label} incomplete delivery or cleanup"));
        }
        if row["backend"] != "rust" {
            if row["core_pid_seen"] != true || row["holder_pid_seen"] != true {
                return Err(format!("{label} incomplete control measurement"));
            }
            continue;
        }
        if row["ok"] != true
            || row["report_valid"] != true
            || row["end_state"] != row["expected"]
            || !row["commit_ms"].as_f64().is_some_and(|ms| ms >= 0.)
        {
            return Err(format!("{label} invalid Rust outcome or timing"));
        }
        if row["case"] == "silent"
            && (!row["termination_ms"]
                .as_f64()
                .is_some_and(|v| (-1.0..=250.0).contains(&v))
                || !row["tree_exit_ms"]
                    .as_f64()
                    .is_some_and(|v| (-1.0..=2000.0).contains(&v)))
        {
            return Err(format!(
                "{label} exceeded deadline tolerance or missing exit"
            ));
        }
    }
    let sorted = |backend: &str, case: &str, key: &str| {
        let mut values = rows
            .iter()
            .filter(|r| r["backend"] == backend && (case == "all" || r["case"] == case))
            .map(|r| r[key].as_f64().unwrap())
            .collect::<Vec<_>>();
        values.sort_by(f64::total_cmp);
        values
    };
    for (case, limit) in [("done", 100.), ("hold", 250.)] {
        let values = sorted("rust", case, "commit_ms");
        if values.len() != 30 || values[28] > limit {
            return Err(format!("{case} p95 out of bounds"));
        }
    }
    let resources = |backend: &str| {
        let cpu = sorted(backend, "all", "cpu_ms");
        let peak = sorted(backend, "all", "peak_ws_bytes");
        ((cpu[74] + cpu[75]) / 2., peak[149])
    };
    let (cpu, peak) = resources("rust");
    let (base_cpu, base_peak) = resources("herdr-direct");
    if (cpu > 0.75 * base_cpu && peak > 0.75 * base_peak)
        || cpu > 1.10 * base_cpu
        || peak > 1.10 * base_peak
    {
        return Err("resource comparison failed".into());
    }
    Ok(())
}

fn main() {
    let input = fs::read_to_string(env::args().nth(1).expect("scorecard FILE.jsonl")).unwrap();
    let data: Vec<Value> = input
        .lines()
        .map(|s| serde_json::from_str(s).unwrap())
        .collect();
    let mut keys = HashSet::new();
    for row in &data {
        let key = (
            row["backend"].as_str().unwrap(),
            row["case"].as_str().unwrap(),
            row["round"].as_u64().unwrap(),
        );
        assert!(keys.insert(key), "duplicate {key:?}");
    }
    let cases = ["done", "hold", "silent", "cancel", "flood"];
    let backends = ["rust", "herdr-direct", "herdr"];
    for b in backends {
        for c in cases {
            for r in 1..=30 {
                assert!(keys.contains(&(b, c, r)), "missing {b}/{c}/{r}")
            }
        }
    }
    assert_eq!(keys.len(), 450, "unexpected trial");
    if env::args().nth(2).as_deref() == Some("--gate") {
        if let Err(error) = gate(&data) {
            eprintln!("A15 local check failed: {error}");
            std::process::exit(1);
        }
        eprintln!("A15 local timing, outcome and resource checks passed.");
    }
    println!(
        "| Path | Case | Matched | Launch ms | Commit ms | Receiver ms | Tree exit ms | CPU ms | Peak MiB | Processes | Retained KiB | Total ms |"
    );
    println!("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|");
    for b in backends {
        for case in cases.into_iter().chain(["all"]) {
            let rows = data
                .iter()
                .filter(|r| r["backend"] == b && (case == "all" || r["case"] == case))
                .collect::<Vec<_>>();
            let ok = rows.iter().filter(|r| r["ok"] == true).count();
            print!("| {b} | {case} | {ok}/{} |", rows.len());
            for (k, scale) in [
                ("launch_ms", 1.),
                ("commit_ms", 1.),
                ("callback_ms", 1.),
                ("tree_exit_ms", 1.),
                ("cpu_ms", 1.),
                ("peak_ws_bytes", 1048576.),
                ("processes", 1.),
                ("retained_bytes", 1024.),
                ("elapsed_ms", 1.),
            ] {
                let s =
                    if case == "all" && matches!(k, "commit_ms" | "callback_ms" | "tree_exit_ms") {
                        "—".into()
                    } else {
                        metric(&rows, k, scale)
                    };
                print!(" {s} |");
            }
            println!();
        }
    }
}

#[test]
fn release_decision_fails_closed() {
    let mut data = vec![];
    for backend in ["rust", "herdr", "herdr-direct"] {
        for case in ["hold", "done", "silent", "cancel", "flood"] {
            for _ in 0..30 {
                data.push(serde_json::json!({
                    "case":case,"backend":backend,"ok":true,"report_valid":true,
                    "event":"finished","expected":"finished","end_state":"finished",
                    "notices":1,"receipt":"accepted","active_end":0,"termination_ms":3,"tree_exit_ms":4,
                    "cpu_ms":if backend=="rust"{50}else{100},"peak_ws_bytes":1,"processes":1,
                    "commit_ms":20,"launch_ms":30,"retained_bytes":1024,"callback_ms":50,
                    "core_pid_seen":true,"holder_pid_seen":true
                }));
            }
        }
    }
    assert!(gate(&data).is_ok());
    data[0]["commit_ms"] = Value::Null;
    assert!(gate(&data).is_err());
    data[0]["commit_ms"] = Value::from(251);
    assert!(gate(&data).is_ok()); // one outlier does not change nearest-rank p95
    data[1]["commit_ms"] = Value::from(251);
    assert!(gate(&data).is_err());
    data[1]["commit_ms"] = Value::from(250);
    data[0]["peak_ws_bytes"] = Value::from(2);
    assert!(gate(&data).is_err());
}

#[test]
fn nearest_rank_and_missing_data() {
    let values = (1..=30)
        .map(Value::from)
        .map(|x| serde_json::json!({"x":x}))
        .collect::<Vec<_>>();
    let mut rows = values.iter().collect::<Vec<_>>();
    assert_eq!(metric(&rows, "x", 1.), "15.5/29.0");
    rows.push(&Value::Null);
    assert_eq!(metric(&rows, "x", 1.), "15.5/29.0 (30)");
    assert_eq!(metric(&rows, "y", 1.), "—");
}
