//! Plan digests and exact failures recorded from the last Python graph (cf90423).
use graph_engine::{compat, domain::execution};

// This integration test has its own process and a private Codex cache.
#[test]
fn native_plans_preserve_catalog_selection_and_replay() {
    let home = tempfile::tempdir().unwrap();
    std::env::set_var("CODEX_HOME", home.path());
    let cache = home.path().join("models_cache.json");
    check_dormant_research(&cache);
    let fixtures: serde_json::Value =
        serde_json::from_str(include_str!("fixtures/compat/catalog.json")).unwrap();
    let cases = fixtures["cases"].as_array().unwrap();
    assert_eq!(cases.len(), 28);
    for (index, case) in cases.iter().enumerate() {
        let catalog = &fixtures["catalogs"][case["cache"].as_u64().unwrap() as usize];
        if catalog.is_null() {
            if cache.exists() {
                std::fs::remove_file(&cache).unwrap();
            }
        } else {
            std::fs::write(&cache, serde_json::to_vec(catalog).unwrap()).unwrap();
        }
        let mut task = compat::loads(br#"{"schema_version":1,"task_id":"T","request_mode":"delivery","risk_level":"low","minimum_route":"full_delivery","mandatory_impact_tags":[]}"#).unwrap();
        let value = |v: &serde_json::Value| compat::loads(&serde_json::to_vec(v).unwrap()).unwrap();
        if let Some(overrides) = case.get("overrides") {
            task.set("model_overrides", value(overrides));
        }
        let host = case["host"].as_str().unwrap();
        let result = match case.get("stored") {
            Some(stored) => {
                execution::reconstruct_execution_plan("RUN-1", &task, &value(stored), None)
            }
            None if matches!(host, "codex" | "codex-astra") && case.get("digest").is_some() => {
                let current = execution::build_execution_plan("RUN-1", &task, None, host).unwrap();
                assert_eq!(current["catalog_revision"].as_i64(), Some(14));
                assert!(current.get("external_economy_option").is_none());
                assert!(current["assignments"]
                    .as_list()
                    .unwrap()
                    .iter()
                    .all(|row| row.get("dispatch_runtime").is_none()));
                assert!(execution::reconstruct_execution_plan("RUN-1", &task, &current, None)
                    .unwrap()
                    .py_eq(&current));
                let mut previous = current;
                previous.set("catalog_revision", 13_i64.into());
                let historical =
                    execution::reconstruct_execution_plan("RUN-1", &task, &previous, None).unwrap();
                assert!(historical["external_economy_option"]["dispatch_runtime"].is_text("opencode-cli"));
                if host == "codex" {
                    for node in ["impact_mapper", "code_reviewer_naming", "test_engineer"] {
                        let row = execution::assignment_for(&historical, node).unwrap();
                        assert!(row["dispatch_runtime"].is_text("opencode-cli"));
                        assert!(row["reasoning_effort"].is_text("xhigh"));
                    }
                }
                Ok(historical)
            }
            None => execution::build_execution_plan("RUN-1", &task, None, host),
        };
        if let Some(error) = case["error"].as_str() {
            assert_eq!(result.unwrap_err(), error, "case {index}");
        } else {
            assert_eq!(
                result.unwrap()["plan_digest"].text().as_deref(),
                case["digest"].as_str(),
                "case {index}"
            );
        }
    }
}

fn check_dormant_research(cache: &std::path::Path) {
    use serde_json::json;
    let research = ["design_research_architecture", "design_research_validation"];
    let pin = json!({"model":"gpt-7.3-sol", "reasoning_effort":"xhigh"});
    let build = |brief: &serde_json::Value, host: &str| {
        let task = compat::loads(&serde_json::to_vec(brief).unwrap()).unwrap();
        let plan = execution::build_execution_plan("RUN", &task, None, host)?;
        let replay = execution::reconstruct_execution_plan("RUN", &task, &plan, None)?;
        assert!(plan.py_eq(&replay));
        Ok::<_, String>(plan)
    };
    let mut brief = json!({
        "schema_version":2, "task_id":"T", "request_mode":"delivery",
        "mandatory_impact_tags":[], "model_sizing":{"scope_extent":"bounded","uncertainty":"low"},
        "model_overrides":{"impact_mapper":pin, "code_reviewer_naming":pin,
            "publication_assignment":pin, "test_engineer":pin}
    });
    for (route, risk, size) in [("fast_path", "low", "small"), ("full_delivery", "critical", "large")] {
        brief["minimum_route"] = json!(route);
        brief["risk_level"] = json!(risk);
        for visibility in ["list", "hide"] {
            let catalog = json!({"models":[
                {"slug":"gpt-7.3-sol", "visibility":"list", "supported_reasoning_levels":[{"effort":"xhigh"}]},
                {"slug":"gpt-7.4-sol", "visibility":visibility, "supported_reasoning_levels":[{"effort":"low"}]}
            ]});
            std::fs::write(cache, catalog.to_string()).unwrap();
            for pinned in [None, Some(research[0]), Some(research[1])] {
                let mut task = brief.clone();
                if let Some(node) = pinned {
                    task["model_overrides"][node] = pin.clone();
                }
                let plan = build(&task, "codex").unwrap();
                assert!(plan["size"].is_text(size));
                assert!(plan.py_eq(&build(&task, "codex").unwrap()));
                assert_eq!(plan.get("helper_recommendation").is_some(), visibility == "list");
                for node in research {
                    let row = execution::assignment_for(&plan, node).unwrap();
                    let low = visibility == "list" && pinned != Some(node);
                    assert!(row["model"].is_text(if low { "gpt-7.4-sol" } else { "gpt-7.3-sol" }));
                    assert!(row["reasoning_effort"].is_text(if low { "low" } else { "xhigh" }));
                    assert!(row["dispatch_when"].is_text("legacy research workflow only"));
                    assert!(row.get("dispatch_runtime").is_none());
                }
            }
        }
    }
    for node in ["impact_mapper", "code_reviewer_naming", "publication_assignment"] {
        let mut missing = brief.clone();
        missing["model_overrides"].as_object_mut().unwrap().remove(node);
        assert!(build(&missing, "codex").unwrap_err().contains("supports low"));
    }
    for node in ["test_engineer", research[0]] {
        let mut invalid = brief.clone();
        invalid["model_overrides"][node] = json!({"model":"gpt-7.3-sol","reasoning_effort":"low"});
        assert!(build(&invalid, "codex").is_err());
    }
    let catalog = json!({"models":[{"slug":"gpt-7.5-astra","visibility":"list",
        "supported_reasoning_levels":[{"effort":"high"},{"effort":"medium"}]}]});
    std::fs::write(cache, catalog.to_string()).unwrap();
    for pair in brief["model_overrides"].as_object_mut().unwrap().values_mut() {
        *pair = json!({"model":"gpt-7.5-astra","reasoning_effort":"high"});
    }
    let plan = build(&brief, "codex-astra").unwrap();
    let row = execution::assignment_for(&plan, research[1]).unwrap();
    assert!(row["model"].is_text("gpt-7.5-astra"));
    assert!(row["reasoning_effort"].is_text("medium"));

    let terra = json!({"model":"gpt-6.1-terra","reasoning_effort":"xhigh"});
    let pins = brief["model_overrides"].as_object_mut().unwrap();
    for &(node, role) in execution::NODE_ROLES {
        if role != "supervisor" && !research.contains(&node) {
            pins.insert(node.into(), terra.clone());
        }
    }
    for key in ["publication_assignment", "simplification_assignment", "supervisor_recommendation"] {
        pins.insert(key.into(), terra.clone());
    }
    assert_eq!(pins.len(), 17);
    let preferred = build(&brief, "codex").unwrap();
    let row = execution::assignment_for(&preferred, research[0]).unwrap();
    assert!(row["model"].is_text("gpt-7.5-astra"));
    let catalog = json!({"models":[{"slug":"gpt-6.1-terra","visibility":"list",
        "supported_reasoning_levels":[{"effort":"xhigh"}]}]});
    std::fs::write(cache, catalog.to_string()).unwrap();
    let plan = build(&brief, "codex").unwrap();
    for node in research {
        let row = execution::assignment_for(&plan, node).unwrap();
        assert!(row["model"].is_text("gpt-6.1-terra"));
        assert!(row["reasoning_effort"].is_text("xhigh"));
        assert!(row.get("dispatch_runtime").is_none());
        brief["model_overrides"][node] = terra.clone();
    }
    let pinned = build(&brief, "codex").unwrap();
    assert!(pinned["assignments"].py_eq(&plan["assignments"]));
    brief["model_overrides"].as_object_mut().unwrap().remove(research[0]);
    brief["model_overrides"]["supervisor_recommendation"]["model"] =
        json!(graph_engine::domain::hosts::MUSE_MODEL);
    assert!(build(&brief, "codex").is_err());
}
