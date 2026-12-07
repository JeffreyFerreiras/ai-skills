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
import tarfile
import uuid

import yaml

from client import run_model
from surface import domain, surface


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = json.loads((HERE / "preregistration.json").read_text(encoding="utf-8"))


def git(root, *arguments, input=None):
    return subprocess.run(
        ["git", "-C", str(root), "-c", "core.autocrlf=false", "-c", "core.hooksPath=.git/no-hooks", *arguments],
        check=True, capture_output=True, input=input,
    ).stdout


def source_files(revision=SPEC["source"]):
    data = git(ROOT, "archive", revision)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        return {item.name: archive.extractfile(item).read() for item in archive if item.isfile()}


def snapshot(root, files, condition):
    root.mkdir()
    for path, data in files.items():
        if surface(path) and condition != "A":
            if path == "AGENTS.md":
                data = SPEC["minimal_root"].encode()
            elif condition == "C" or not domain(path, SPEC["domain_paths"]):
                continue
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    git(root, "init", "--quiet", "--initial-branch=trial")
    git(root, "add", "--force", "--all")
    git(root, "-c", "user.name=Evaluation", "-c", "user.email=eval@invalid", "commit", "-qm", "Input")
    listing = git(root, "ls-tree", "-rz", "HEAD").decode().split("\0")
    assert not git(root, "status", "--porcelain")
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


def solve(directory, case, tree, isolated):
    task = SPEC["tasks"][case["task"]]
    repo = directory / "repo"
    receipts = directory / "tool-receipts.jsonl"
    receipts.touch()
    seen = set()
    catalog = []
    for path in sorted(tree):
        if re.fullmatch(r"skills/[^/]+/SKILL\.md", path):
            text = (repo / path).read_text(encoding="utf-8")
            frontmatter = re.match(r"\A---\n(.*?)\n---(?:\n|$)", text, re.DOTALL)
            if frontmatter is None:
                raise ValueError(f"Missing frontmatter: {path}")
            summary = yaml.safe_load(frontmatter.group(1))["description"]
            catalog.append(f"{path}: {summary.strip()}")
    root = (repo / "AGENTS.md").read_bytes()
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
                data = (repo / path).read_bytes()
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

    instructions = (
        "Use list_paths, read_file and write_file to work on the snapshot. The runner applies your writes "
        "and runs verification after you finish. Do not use outside files or ask for additional input. "
        "Only edit " + ", ".join(task["editable"]) + ".\n\n"
        + root.decode() + "\n\nAvailable skill entrypoints (open as relevant)\n" + catalog_text
    )
    note, usage = run_model(isolated, SPEC["solver"], instructions, task["prompt"],
                            directory / "solver.jsonl", TOOLS, call)
    raw = git(repo, "diff", "--no-ext-diff", "--no-color", "--no-renames", "--", *task["editable"])
    blinded = b"\n".join(line for line in raw.split(b"\n") if not line.startswith(b"index "))
    (directory / "candidate.diff").write_bytes(blinded)
    dump(directory / "solver-result.json", {"read_paths": sorted(seen), "usage": usage,
         "candidate_sha256": sha(blinded), "note": note})


def run(output, jobs):
    output.mkdir()
    isolated = output / "adapter"
    isolated.mkdir()
    files = source_files()
    common = {path for path in files if not surface(path)}
    cases = [
        {"condition": condition, "task": task, "replicate": number, "id": uuid.uuid4().hex[:12]}
        for condition in SPEC["conditions"] for task in SPEC["tasks"]
        for number in range(1, SPEC["replicates_per_task_and_condition"] + 1)
    ]
    random.Random(SPEC["order_seed"]).shuffle(cases)
    dump(output / "private-map.json", cases)
    tree_by_condition = {}
    pending = []
    for case in cases:
        directory = output / case["id"]
        directory.mkdir()
        tree = snapshot(directory / "repo", files, case["condition"])
        expected = {path for path in files if path in common or case["condition"] == "A"
                    or path == "AGENTS.md"
                    or (case["condition"] == "B" and domain(path, SPEC["domain_paths"]))}
        assert expected == tree.keys()
        assert tree_by_condition.setdefault(case["condition"], tree) == tree
        case["start_commit"] = git(directory / "repo", "rev-parse", "HEAD").decode().strip()
        pending.append((directory, case, tree, isolated))
    assert all({path: tree[path] for path in common}
               == {path: tree_by_condition["A"][path] for path in common} for tree in tree_by_condition.values())
    dump(output / "private-map.json", cases)
    dump(output / "isolation.json", {"common_files": len(common), "committed_files": {
         condition: len(tree) for condition, tree in tree_by_condition.items()}, "in_scope_files": {
         condition: sorted(path for path in tree if surface(path)) for condition, tree in tree_by_condition.items()}})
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
