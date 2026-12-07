"""Build fixtures and measure the preregistered outcomes."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


TICKS = chr(96) * 3
BRIEF = "skills/video-production-brief"
NOTEBOOK = "skills/notebooklm-video"
TOOLKIT = "tools/system-design-video"


def load(path):
    spec = importlib.util.spec_from_file_location("candidate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def markdown(repo, fixture):
    module = load(repo / "scripts/build-docs.py")
    doc = fixture / "input.md"
    anchor = fixture / "anchors.md"
    expected = {}
    observed = {}

    def check(name, content, anchors, errors=()):
        doc.write_text(content, encoding="utf-8")
        anchor.write_text(anchors, encoding="utf-8")
        expected[name] = list(errors)
        observed[name] = module.check_links(fixture, [doc])

    explicit = '<div id="real"></div>'
    spoof = '<div id="spoof"></div>'
    target = "[spoof](anchors.md#spoof)"
    missing = "input.md: missing anchor anchors.md#spoof"
    check("basic-fence", target, f"{explicit}\n{TICKS}html\n{spoof}\n{TICKS}\n", [missing])
    check("indented-fence", "   ~~~md\n[example](missing.md)\n  ~~~\n", explicit)
    check("longer-closer", f"{TICKS}md\n[example](missing.md)\n{TICKS}{TICKS}\n[real](anchors.md#real)\n", explicit)
    check("unmatched-fence", target, f"{TICKS}html\n{spoof}\n", [missing])
    check("different-marker", f"~~~\n{TICKS}\n[example](missing.md)\n~~~~\n[real](anchors.md#real)\n", explicit)
    check("explicit-html", "[one](anchors.md#first) [two](anchors.md#second)",
          """<a name='first'></a> <span class="a" id = "second"></span>""")
    check("duplicate-headings", "[one](anchors.md#working-example) [two](anchors.md#working-example-1)",
          "# Working example\n# Working example\n")
    check("actual-broken-links", f"{TICKS}\n[a](hidden.md)\n{TICKS}{TICKS}\n[b](visible.md)\n",
          explicit, ["input.md: missing visible.md"])
    return {name: observed[name] == value for name, value in expected.items()}, observed


def bundle(repo, fixture):
    script = fixture / "scripts/bundle-video-guidance.py"
    script.parent.mkdir()
    shutil.copyfile(repo / script.relative_to(fixture), script)
    module = load(script)
    canonical = fixture / "shared/video-production"
    canonical.mkdir(parents=True)
    approved = b"exact fixture bytes\n"
    (canonical / "Production.md").write_bytes(approved)
    brief = fixture / BRIEF / "assets/Production.md"
    notebook = fixture / NOTEBOOK / "assets/Production.md"
    kept = notebook.with_name("private-example.txt")
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"existing unrelated artifact")
    steps = {}
    scores = {}

    def execute(name, *arguments):
        env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG") if key in os.environ}
        result = subprocess.run([sys.executable, "-B", str(script), *arguments], capture_output=True,
                                encoding="utf-8", errors="replace", cwd=fixture, env=env, timeout=15)
        def normalized(output):
            return output.replace(str(fixture), "<fixture>").replace(fixture.as_posix(), "<fixture>")
        state = {"exit": result.returncode, "stdout": normalized(result.stdout), "stderr": normalized(result.stderr),
                 "brief": brief.read_bytes().decode() if brief.exists() else None,
                 "notebook": notebook.read_bytes().decode() if notebook.exists() else None,
                 "extra": kept.read_bytes().decode() if kept.exists() else None}
        steps[name] = state
        return state

    def selected(*paths):
        return [argument for path in paths for argument in ("--package", path)]

    repair = execute("partial-repair", *selected(BRIEF))
    scores["partial-repair"] = repair["exit"] == 0 and repair["brief"] == approved.decode() and repair["notebook"] is None
    check = execute("partial-check", "--check", *selected(BRIEF))
    scores["partial-check"] = check["exit"] == 0 and check["notebook"] is None
    both = execute("repeat-selection", *selected(BRIEF, NOTEBOOK))
    scores["repeat-selection"] = both["exit"] == 0 and both["brief"] == both["notebook"] == approved.decode()

    brief.parent.mkdir(parents=True, exist_ok=True)
    brief.write_bytes(b"before unknown selector")
    unknown = execute("unknown-key", *selected(BRIEF, "skills/unknown"))
    scores["unknown-key"] = unknown["exit"] != 0 and "skills/unknown" in unknown["stderr"] + unknown["stdout"] and (
        unknown["brief"] == "before unknown selector")
    missing = execute("selected-preflight", *selected(BRIEF, TOOLKIT))
    scores["selected-preflight"] = missing["exit"] != 0 and (
        ("missing" in (missing["stderr"] + missing["stdout"]).lower()
         or "No such file" in missing["stderr"] + missing["stdout"]) and missing["brief"] == unknown["brief"])
    drift = execute("partial-drift", "--check", *selected(BRIEF))
    scores["partial-drift"] = drift["exit"] != 0 and "stale: " + BRIEF in drift["stdout"] + drift["stderr"] and (
        drift["brief"] == unknown["brief"] and drift["notebook"] == approved.decode())

    for names in module.BUNDLES.values():
        for name in names:
            path = canonical / name
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(approved)
    default = execute("default-all")
    scores["default-all"] = default["exit"] == 0 and default["brief"] == approved.decode() and (
        fixture / TOOLKIT / "scripts/production_context.py").read_bytes() == approved
    previous = brief.stat().st_mtime_ns
    noop = execute("clean-no-op", *selected(BRIEF))
    scores["clean-no-op"] = noop["exit"] == 0 and brief.stat().st_mtime_ns == previous and (
        noop["extra"] == "existing unrelated artifact")
    noop["timestamp_unchanged"] = brief.stat().st_mtime_ns == previous
    return scores, steps


def probe(case, repo):
    with tempfile.TemporaryDirectory(prefix="ablation-fixture-") as directory:
        return {"markdown": markdown, "bundle": bundle}[case](repo, Path(directory))


if __name__ == "__main__":
    scores, artifacts = probe(sys.argv[1], Path(sys.argv[2]))
    print(json.dumps({"probes": scores, "artifacts": artifacts}, ensure_ascii=True))
