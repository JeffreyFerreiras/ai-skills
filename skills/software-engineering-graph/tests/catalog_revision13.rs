//! Plan digests and exact failures recorded from the last Python graph (cf90423).
use graph_engine::{compat, domain::execution};

// This integration test has its own process and a private Codex cache.
#[test]
fn native_plans_preserve_catalog_selection_and_replay() {
    let home = tempfile::tempdir().unwrap();
    std::env::set_var("CODEX_HOME", home.path());
    let cache = home.path().join("models_cache.json");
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
