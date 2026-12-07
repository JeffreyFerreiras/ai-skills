"""Build fixtures and measure the preregistered outcomes."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile


TICKS = chr(96) * 3
BRIEF = "skills/video-production-brief"
NOTEBOOK = "skills/notebooklm-video"
TOOLKIT = "tools/system-design-video"
VIDEO_RESOURCES = (
    "Production.md", "scene_bridge.py", "cover_style.py", "cover-references/manifest.json",
    "cover-references/safe-rollbacks-tiktok-cover.png", "cover-references/logical-clocks-tiktok-cover.png",
    "neon-chalk-systems.md", "cloudflare-cinematic-decomposition.md", "teaching-opening.md",
    "production-context.md", "production-preflight.md", "production_context.py", "production-lessons.md",
)


class UnsafeFixture(ValueError):
    pass


def check_fixture(root):
    for current, directories, files in os.walk(root):
        for name in directories + files:
            info = (Path(current) / name).lstat()
            if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
                    or (name in files and (not stat.S_ISREG(info.st_mode) or info.st_size > 1_000_000))):
                raise UnsafeFixture()


def load(path):
    spec = importlib.util.spec_from_file_location("candidate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def markdown(repo, fixture, sandbox, holdouts=False):
    expected = {}

    def check(name, content, anchors, errors=()):
        case = fixture / "cases" / name
        case.mkdir(parents=True)
        (case / "input.md").write_text(content, encoding="utf-8")
        (case / "anchors.md").write_text(anchors, encoding="utf-8")
        expected[name] = list(errors)

    explicit = '<div id="real"></div>'
    spoof = '<div id="spoof"></div>'
    target = "[spoof](anchors.md#spoof)"
    missing = "input.md: missing anchor anchors.md#spoof"
    check("basic-fence", target, f"{explicit}\n\n{TICKS}html\n{spoof}\n{TICKS}\n", [missing])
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
    if holdouts:
        real_missing = ["input.md: missing missing.md"]
        check("blockquote-fence", "> ~~~md\n> [example](hidden.md)\n> ~~~\n\n[real](missing.md)\n", explicit, real_missing)
        check("inline-literal-anchor", "`<a id='ghost'>`\n\n[jump](#ghost)\n", "", ["input.md: missing anchor #ghost"])
        check("short-non-closer", "   ~~~~md\n[example](hidden.md)\n   ~~~\n[example](hidden2.md)\n  ~~~~~\n\n[real](missing.md)\n", explicit, real_missing)
        check("long-non-closer-with-text", "   ~~~md\n   ~~~~~ trailing text\n[example](hidden.md)\n   ~~~\n\n[real](missing.md)\n", explicit, real_missing)
    source = repo / "scripts/build-docs.py"
    if sandbox is None:
        module = load(source)
        observed = {name: module.check_links(fixture / "cases" / name,
                    [fixture / "cases" / name / "input.md"]) for name in expected}
    else:
        shutil.copyfile(source, fixture / "candidate.py")
        entry = fixture / "markdown_adapter.py"
        shutil.copyfile(Path(__file__).with_name(entry.name), entry)
        result = sandbox(fixture, entry, [])
        if result.returncode:
            return {name: False for name in expected}, {"candidate_exit": result.returncode}
        try:
            observed = json.loads(result.stdout)
        except json.JSONDecodeError:
            observed = {}
        if not isinstance(observed, dict) or not observed:
            return {name: False for name in expected}, {"invalid_probe_output": True}
    return {name: observed.get(name) == value for name, value in expected.items()}, observed


def bundle(repo, fixture, sandbox, fresh_pair=False):
    script = fixture / "scripts/bundle-video-guidance.py"
    script.parent.mkdir()
    shutil.copyfile(repo / script.relative_to(fixture), script)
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
        if sandbox is None:
            env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG") if key in os.environ}
            result = subprocess.run([sys.executable, "-B", str(script), *arguments], capture_output=True,
                                    encoding="utf-8", errors="replace", cwd=fixture, env=env, timeout=15)
        else:
            result = sandbox(fixture, script, arguments, writable=True)
            check_fixture(fixture)
        def normalized(output):
            return (output.replace(str(fixture), "<fixture>")
                    .replace(fixture.as_posix(), "<fixture>").replace("/work/", "<fixture>/"))
        state = {"exit": result.returncode, "stdout": normalized(result.stdout), "stderr": normalized(result.stderr),
                 "brief": brief.read_bytes().decode(errors="replace") if brief.is_file() else None,
                 "notebook": notebook.read_bytes().decode(errors="replace") if notebook.is_file() else None,
                 "extra": kept.read_bytes().decode(errors="replace") if kept.is_file() else None}
        steps[name] = state
        return state

    def selected(*paths):
        return [argument for path in paths for argument in ("--package", path)]

    if fresh_pair:
        name = "two-absent-production-outputs"
        pair = execute(name, *selected(BRIEF, NOTEBOOK))
        return {name: pair["exit"] == 0 and pair["brief"] == pair["notebook"] == approved.decode()
                and pair["extra"] == "existing unrelated artifact"}, steps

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

    for name in VIDEO_RESOURCES:
        path = canonical / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(approved)
    default = execute("default-all")
    generated = fixture / TOOLKIT / "scripts/production_context.py"
    scores["default-all"] = (default["exit"] == 0 and default["brief"] == approved.decode()
                             and generated.is_file() and generated.read_bytes() == approved)
    previous = brief.stat().st_mtime_ns if brief.is_file() else None
    noop = execute("clean-no-op", *selected(BRIEF))
    unchanged = previous is not None and brief.is_file() and brief.stat().st_mtime_ns == previous
    scores["clean-no-op"] = noop["exit"] == 0 and unchanged and (
        noop["extra"] == "existing unrelated artifact")
    noop["timestamp_unchanged"] = unchanged
    return scores, steps


def probe(case, repo, *, sandbox=None, holdouts=False):
    with tempfile.TemporaryDirectory(prefix="ablation-fixture-") as directory:
        if case == "markdown":
            return markdown(repo, Path(directory), sandbox, holdouts)
        if case != "bundle":
            raise ValueError(f"Unknown probe task: {case}")
        scores, artifacts = bundle(repo, Path(directory), sandbox)
    if holdouts:
        with tempfile.TemporaryDirectory(prefix="ablation-fresh-pair-") as directory:
            extra, observations = bundle(repo, Path(directory), sandbox, fresh_pair=True)
            scores.update(extra)
            artifacts.update(observations)
    return scores, artifacts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("markdown", "bundle"))
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--trusted-tree", action="store_true", help="Run known local code directly")
    parser.add_argument("--holdouts", action="store_true", help="Also run post-registration regression cases")
    args = parser.parse_args()
    from probe_sandbox import execute

    scores, artifacts = probe(args.task, args.checkout, sandbox=None if args.trusted_tree else execute, holdouts=args.holdouts)
    print(json.dumps({"probes": scores, "artifacts": artifacts}, ensure_ascii=True))
    raise SystemExit(0 if all(scores.values()) else 1)
