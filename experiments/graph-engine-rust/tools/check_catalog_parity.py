"""Check the staged graph-parity binary against the current checkout's Python planner."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "skills/software-engineering-graph"))
from graph_engine import execution


def row(name, *levels, visible=True):
    return {"slug": name, "visibility": "list" if visible else "hide",
            "supported_reasoning_levels": [{"effort": level} for level in levels]}


def check(binary, home):
    task = dict(schema_version=1, task_id="T", request_mode="delivery", risk_level="low",
                minimum_route="full_delivery", mandatory_impact_tags=[])
    cache = home / "models_cache.json"
    count = 0

    def compare(host, brief, stored=None):
        nonlocal count
        request = dict(op="execution", function="reconstruct" if stored else "build",
                       host=host, value=brief, stored=stored)
        response = json.loads(subprocess.check_output([binary], input=json.dumps(request).encode() + b"\n"))
        count += 1
        try:
            if stored:
                plan = execution.reconstruct_execution_plan("RUN-1", brief, stored)
            else:
                plan = execution.build_execution_plan("RUN-1", brief, host=host)
        except ValueError as error:
            if response["ok"] or response["error"]["message"] != str(error):
                raise AssertionError((host, str(error), response.get("error"))) from error
            return None
        if not response["ok"]:
            raise AssertionError(response["error"])
        actual = response["result"]
        if actual != plan:
            raise AssertionError((host, [k for k in plan.keys() | actual.keys() if plan.get(k) != actual.get(k)]))
        return plan

    for host in ("codex", "codex-astra", "claude", "cursor"):
        compare(host, task)
    rows = [row("gpt-6.9-sol", "low", "xhigh"), row("gpt-6.10-sol", "xhigh", "persistent"),
            row("gpt-6.11-sol", "low", visible=False), row("gpt-7-astra", "medium"),
            row("gpt-6.10-astra", "high"), row("gpt-5.6-sol", "low"), None, {}]
    for host in ("codex", "codex-astra"):
        cache.write_text(json.dumps({"models": rows}), encoding="utf-8")
        plan = compare(host, task)
        if plan is None:
            raise AssertionError("visible catalog rejected")
        for name in ("gpt-6.9-sol", "gpt-6.11-sol", "gpt-6-astra", "gpt-5.6-sol"):
            compare(host, dict(task, model_overrides={"tech_lead": {"model": name, "reasoning_effort": "xhigh"}}))
        for data in ({"models": []}, {"models": "invalid"}):
            cache.write_text(json.dumps(data), encoding="utf-8")
            compare(host, task)
            if compare(host, task, plan) != plan:
                raise AssertionError("approved plan changed during replay")
        for revision in ([10, 11, 12] if host == "codex" else [10]):
            compare(host, task, dict(host=host, catalog_revision=revision))
    cache.write_text(json.dumps({"models": [row("gpt-8-astra", "medium", "high")]}), encoding="utf-8")
    explicit = dict(task, model_overrides={
        key: {"model": "gpt-8-astra", "reasoning_effort": "medium"}
        for key in ("impact_mapper", "design_research_architecture", "design_research_validation",
                    "code_reviewer_naming", "publication_assignment")
    })
    plan = compare("codex-astra", explicit)
    if not plan or "helper_recommendation" in plan or "economy_fanout_option" in plan:
        raise AssertionError("explicit assignments require no optional Sol recommendation")
    cache.unlink()
    compare("codex-astra", explicit, plan)
    print(f"{count} planner comparisons passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, CODEX_HOME=directory):
        check(sys.argv[1], Path(directory))
