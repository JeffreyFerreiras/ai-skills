"""Run the preregistered ablation and collect isolated solver outputs."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import io
import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tarfile
import uuid

import yaml

from client import run_model
from surface import domain, surface


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = json.loads((HERE / "preregistration.json").read_text(encoding="utf-8"))


def git(root, *arguments, input=None, env=None):
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.autocrlf=false", "-c", "core.hooksPath=.git/no-hooks",
         "-c", "commit.gpgSign=false", *arguments],
        check=True, capture_output=True, input=input, env=env,
    ).stdout


def source_files(revision=SPEC["source"]):
    data = git(ROOT, "archive", revision)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        return {item.name: archive.extractfile(item).read() for item in archive if item.isfile()}


def visible_paths(paths, condition, *, structured=False):
    return {path for path in paths if condition == "A" or not surface(path, structured=structured) or path == "AGENTS.md"
            or (condition == "B" and domain(path, SPEC["domain_paths"]))}


def trial_assignment(case):
    return {key: case[key] for key in ("id", "condition", "task", "replicate", "start_commit")}


def isolation_record(paths, cases=None):
    guidance = {path for path in paths if surface(path, structured=False)}
    record = {"visibility": "overlay-v3", "common_files": len(paths) - len(guidance),
              "committed_files": {c: len(paths) for c in SPEC["conditions"]},
              "in_scope_files": {c: sorted(visible_paths(guidance, c)) for c in SPEC["conditions"]}}
    if cases is not None:
        assignments = [trial_assignment(c) for c in sorted(cases, key=lambda c: c["id"])]
        record["assignment_sha256"] = sha(json.dumps(assignments, sort_keys=True).encode())
    return record


def root_guidance(original, condition):
    return original if condition == "A" else SPEC["minimal_root"].encode()


def snapshot(root, files):
    root.mkdir()
    for path, data in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    git(root, "init", "--quiet", "--initial-branch=trial")
    git(root, "add", "--force", "--all")
    git(root, "-c", "user.name=Evaluation", "-c", "user.email=eval@invalid", "commit", "-qm", "Input")
    listing = git(root, "ls-tree", "-rz", "HEAD").decode().split("\0")
    if git(root, "status", "--porcelain"):
        raise ValueError("Dirty starting checkout")
    return dict((path, metadata) for metadata, path in (line.split("\t", 1) for line in listing if line))


def tool(name, description, fields, required):
    return {
        "type": "function", "name": name, "description": description, "deferLoading": False,
        "inputSchema": {"type": "object", "properties": fields, "required": required, "additionalProperties": False},
    }


STRING = {"type": "string"}
INTEGER = {"type": "integer", "minimum": 1}
TOOLS = [
    tool("list_paths", "List committed repository paths by prefix.", {"prefix": STRING}, ["prefix"]),
    tool("read_file", "Read current text for a path tracked at the start, including your edits. Lines start at 1.", {
        "path": STRING, "start": INTEGER, "end": INTEGER,
    }, ["path"]),
    tool("write_file", "Replace the entire contents of an editable file with UTF-8 text.", {
        "path": STRING, "text": STRING,
    }, ["path", "text"]),
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    pending = path.with_suffix(path.suffix + ".tmp")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def trial_guidance(repo, tree, condition, task):
    catalog = []
    for path in sorted(tree):
        if re.fullmatch(r"skills/[^/]+/SKILL\.md", path):
            text = (repo / path).read_text(encoding="utf-8")
            frontmatter = re.match(r"\A---\n(.*?)\n---(?:\n|$)", text, re.DOTALL)
            if frontmatter is None:
                raise ValueError(f"Missing frontmatter: {path}")
            summary = yaml.safe_load(frontmatter.group(1))["description"]
            catalog.append(f"{path}: {summary.strip()}")
    root = root_guidance((repo / "AGENTS.md").read_bytes(), condition)
    catalog_text = "\n".join(catalog)
    instructions = (
        "Use list_paths, read_file and write_file to work on the snapshot. The runner applies your writes "
        "and runs verification after you finish. Do not use outside files or ask for additional input. "
        "Only edit " + ", ".join(task["editable"]) + ".\n\n"
        + root.decode() + "\n\nAvailable skill entrypoints (open as relevant)\n" + catalog_text
    )
    return root, catalog, instructions


def candidate_diff(repo, editable):
    raw = git(repo, "diff", "HEAD", "--no-ext-diff", "--no-color", "--no-renames", "--", *editable)
    return b"\n".join(line for line in raw.split(b"\n") if not line.startswith(b"index "))


def solve(directory, case, tree, isolated):
    assignment = trial_assignment(case)
    task = SPEC["tasks"][case["task"]]
    repo = directory / "repo"
    receipts = directory / "tool-receipts.jsonl"
    receipts.touch()
    seen = set()
    root, catalog, instructions = trial_guidance(repo, tree, case["condition"], task)
    catalog_text = "\n".join(catalog)
    dump(directory / "injection.json", {"root_sha256": sha(root), "root_bytes": len(root),
         "catalog_sha256": sha(catalog_text.encode()), "catalog_bytes": len(catalog_text.encode()),
         "catalog_paths": [item.split(":", 1)[0] for item in catalog]})

    def call(name, args):
        path = args.get("path")
        try:
            if name == "list_paths":
                content = "\n".join(p for p in sorted(tree) if p.startswith(args["prefix"]))
            elif name == "read_file":
                if path not in tree or path.startswith("tests/behavioral/") or path.endswith("/expected-findings.json"):
                    raise ValueError("Path unavailable")
                data = root if path == "AGENTS.md" else (repo / path).read_bytes()
                lines = data.decode("utf-8").splitlines(keepends=True)
                start, end = args.get("start", 1), args.get("end", len(lines))
                content = "".join(lines[start - 1:end])
                if len(content) > 70_000:
                    raise ValueError("Use a smaller line range")
                seen.add(path)
            elif name == "write_file":
                if path not in task["editable"]:
                    raise ValueError("Path is outside the editable set")
                content = args["text"]
                if len(content.encode()) > 90_000:
                    raise ValueError("Write is too large")
                (repo / path).write_bytes(content.encode())
                content = "Written."
            else:
                raise RuntimeError(f"Unaccounted tool: {name}")
            result = {"success": True, "contentItems": [{"type": "inputText", "text": content}]}
        except (OSError, UnicodeError, ValueError, KeyError) as error:
            result = {"success": False, "errorMessage": str(error)}
        with receipts.open("a", encoding="utf-8") as log:
            receipt = {"tool": name, "path": path, "selector": {k: v for k, v in args.items() if k != "text"},
                       "success": result["success"], "sha256": sha(content.encode()) if result["success"] else None}
            log.write(json.dumps(receipt, ensure_ascii=False) + "\n")
        return result

    note, usage = run_model(isolated, SPEC["solver"], instructions, task["prompt"],
                            directory / "solver.jsonl", TOOLS, call)
    blinded = candidate_diff(repo, task["editable"])
    (directory / "candidate.diff").write_bytes(blinded)
    dump(directory / "solver-result.json", {"assignment": assignment, "read_paths": sorted(seen), "usage": usage,
         "candidate_sha256": sha(blinded), "note": note})


def run(output, jobs):
    output.mkdir()
    isolated = output / "adapter"
    isolated.mkdir()
    files = source_files()
    cases = [
        {"condition": condition, "task": task, "replicate": number, "id": uuid.uuid4().hex[:12]}
        for condition in SPEC["conditions"] for task in SPEC["tasks"]
        for number in range(1, SPEC["replicates_per_task_and_condition"] + 1)
    ]
    random.Random(SPEC["order_seed"]).shuffle(cases)
    dump(output / "private-map.json", cases)
    full_tree = None
    source_tree = git(ROOT, "rev-parse", SPEC["source"] + "^{tree}").strip()
    pending = []
    for case in cases:
        directory = output / case["id"]
        directory.mkdir()
        repo = directory / "repo"
        tree = snapshot(repo, files)
        if full_tree is None:
            full_tree = tree
        if files.keys() != tree.keys() or tree != full_tree or git(repo, "rev-parse", "HEAD^{tree}").strip() != source_tree:
            raise ValueError("Trial Git trees must match the complete registered source tree")
        for script in ("build-docs.py", "bundle-video-guidance.py"):
            subprocess.run([sys.executable, "-B", str(repo / "scripts" / script), "--check"],
                           cwd=repo, check=True, capture_output=True)
        view = visible_paths(tree, case["condition"])
        case["start_commit"] = git(directory / "repo", "rev-parse", "HEAD").decode().strip()
        pending.append((directory, case, view, isolated))
    dump(output / "private-map.json", cases)
    dump(output / "isolation.json", isolation_record(files, cases))
    failed = False
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(solve, *item): item[0] for item in pending}
        for future in as_completed(futures):
            directory = futures[future]
            try:
                future.result()
            except Exception as error:
                failed = True
                dump(directory / "error.json", {"error": repr(error)})
                print(directory.name, "failed", repr(error), flush=True)
            else:
                print(directory.name, "solver complete", flush=True)
    return not failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.output.resolve(), args.jobs) else 1)
