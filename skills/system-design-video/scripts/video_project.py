#!/usr/bin/env python3
"""Local video project helpers. No installation, synthesis, upload, or review approval."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

from check_video_spec import frame_at, validate_spec
from cut_review import (build_editor_evidence, build_evidence, build_sample_bundle, check_plan, check_reviews,
                        logical_input_name, phone_file_hashes, phone_files)
from scene_bridge import check_record, check_spec_mapping, require, text


SKILL = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def file_hash(path):
    hasher = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def atomic_json(path, value, temporary_path=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        stream = (Path(temporary_path).open("x", encoding="utf-8") if temporary_path is not None else
                  tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False))
        with stream:
            temporary = Path(stream.name)
            json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def is_linked_path(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    # Windows exposes reparse attributes on Python 3.10+, before Path.is_junction.
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def local_path(project, name):
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Expected a project-relative path: {name}")
    path = project / relative
    for part in (path, *path.parents):
        if part == project:
            break
        if is_linked_path(part):
            raise ValueError(f"Linked paths are unsupported: {name}")
    if not path.resolve().is_relative_to(project):
        raise ValueError(f"Path escapes the project: {name}")
    return path


def initialize(project):
    if project.exists():
        raise ValueError("Choose a new project directory; init never merges or overwrites work")
    shutil.copytree(SKILL / "assets/remotion-starter", project)
    shutil.copyfile(SKILL / "assets/reference-video.json", project / "video-spec.json")
    return {"project": str(project), "installed_dependencies": False}


def preflight(project, spec, capabilities, ffmpeg="ffmpeg", ffprobe="ffprobe", *, renderer_root=None):
    tools = {}
    for name, executable, flag in (("node", "node", "--version"),
                                    ("ffmpeg", ffmpeg, "-version"),
                                    ("ffprobe", ffprobe, "-version")):
        path = shutil.which(executable)
        item = {"path": path, "status": "unavailable"}
        if path:
            try:
                result = subprocess.run([path, flag], capture_output=True, text=True, timeout=15)
                lines = (result.stdout + result.stderr).splitlines()
                item.update(status="available" if result.returncode == 0 else "unavailable",
                            version=lines[0] if lines else "", exit_code=result.returncode)
            except (OSError, subprocess.TimeoutExpired) as error:
                item["error"] = str(error)
        tools[name] = item
    renderer = spec["profile"]["renderer"]
    if renderer == "remotion":
        package_root = project / renderer_root if renderer_root is not None else project
        runtime = package_root / "node_modules/@remotion/renderer/package.json"
        tools["renderer"] = {"status": "available" if runtime.is_file() else "unavailable",
                             "evidence": str(runtime), "scope": "package presence, not a render test"}
    else:
        tools["renderer"] = {"status": "available" if shutil.which(renderer) else "unavailable",
                             "scope": "executable discovery, not a render test"}
    required = ["independent_review", "hardware"]
    if spec["profile"]["narrated"]:
        required += ["voice", "alignment", "listening"]
    declared = {}
    # Keep reporting the optional player capability, including failed probes.
    for name in [*required, "playback"]:
        item = capabilities.get(name, {})
        if item.get("status") not in ("available", "unavailable", "unknown"):
            item = {"status": "unknown"}
        if item.get("status") == "available" and not item.get("evidence"):
            item = {"status": "unknown", "reason": "No capability evidence supplied"}
        declared[name] = item
    unresolved = [key for key, item in tools.items() if item["status"] != "available"]
    unresolved.extend(key for key in required if declared[key]["status"] != "available")
    return {"ready_to_attempt": not unresolved, "tools": tools, "declared": declared,
            "unresolved": unresolved, "free_bytes": shutil.disk_usage(project).free,
            "scope": "Inventory and operator-supplied evidence; no quality approval or installation"}


def snapshot(project, paths, plan, baseline=None):
    entries = {}
    for name in paths:
        root = local_path(project, name)
        if not root.exists():
            if baseline is None:
                raise ValueError(f"Missing scope path: {name}")
            continue
        pending = [root]
        while pending:
            path = pending.pop()
            relative = path.relative_to(project).as_posix()
            local_path(project, relative)
            if path.name == ".git":
                raise ValueError("Do not snapshot Git metadata or embedded repositories")
            if path.is_file():
                entries[relative] = {"path": relative, "sha256": file_hash(path),
                                     "mode": path.stat().st_mode, "kind": "file"}
            elif path.is_dir():
                entries[relative] = {"path": relative, "kind": "directory"}
                # Validate each child before descending into it, including junctions.
                pending.extend(path.iterdir())
            else:
                raise ValueError(f"Unsupported file kind: {relative}")
    if baseline is not None:
        if digest({k: v for k, v in baseline.items() if k != "digest"}) != baseline.get("digest"):
            raise ValueError("Baseline manifest integrity mismatch")
        if baseline["project"] != str(project) or baseline["scope"] != sorted(set(paths)):
            raise ValueError("Baseline workspace/scope mismatch")
        for entry in baseline["entries"]:
            if entry["path"] not in entries:
                entries[entry["path"]] = (entry if entry["kind"] == "deleted" else
                                          {"path": entry["path"], "kind": "deleted", "base": entry})
    value = {"schema_version": 1, "project": str(project), "scope": sorted(set(paths)),
             "plan": plan, "entries": sorted(entries.values(), key=lambda item: item["path"])}
    return {**value, "digest": digest(value)}


def verify_manifest(manifest):
    content = {key: value for key, value in manifest.items() if key != "digest"}
    if digest(content) != manifest.get("digest"):
        raise ValueError("Manifest integrity mismatch")
    current = snapshot(Path(manifest["project"]), manifest["scope"], manifest["plan"], manifest)
    if current["digest"] != manifest["digest"]:
        raise ValueError("Artifact changed since snapshot; previous evidence is stale")


def record(state_path, manifest, entry):
    if not isinstance(entry, dict) or entry.get("kind") not in ("dispatch", "validation", "review", "checkpoint"):
        raise ValueError("Entry kind must be dispatch, validation, review, or checkpoint")
    if not entry.get("stage") or not entry.get("identity"):
        raise ValueError("Entry requires stage and identity")
    state_path = Path(state_path).resolve()
    backup = state_path.with_suffix(state_path.suffix + ".previous")
    lock = state_path.with_suffix(state_path.suffix + ".lock")
    state_temporary = state_path.with_suffix(state_path.suffix + ".tmp")
    backup_temporary = backup.with_suffix(backup.suffix + ".tmp")
    write_paths = (state_path, backup, lock, state_temporary, backup_temporary)
    project = Path(manifest["project"])
    for scope in manifest["scope"]:
        path = local_path(project, scope).resolve()
        for destination in write_paths:
            if destination == path or destination.is_relative_to(path):
                raise ValueError("Recovery state and sidecars must be outside candidate scope")
    for destination in write_paths:
        if is_linked_path(destination):
            raise ValueError(f"Linked recovery files are unsupported: {destination}")
    for temporary in (state_temporary, backup_temporary):
        if temporary.exists():
            raise ValueError(f"Recovery temporary file already exists; reconcile it first: {temporary}")
    verify_manifest(manifest)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("x", encoding="utf-8"):
        pass
    try:
        previous = read_json(state_path) if state_path.exists() else None
        if previous and digest({k: v for k, v in previous.items() if k != "integrity"}) != previous.get("integrity"):
            raise ValueError("Checkpoint integrity mismatch; recover the last good record")
        if previous and previous["project"] != str(project):
            raise ValueError("Checkpoint belongs to another project")
        receipts = previous["receipts"] if previous else []
        value = {"schema_version": 1, "sequence": len(receipts) + 1, "project": str(project),
                 "previous_integrity": previous["integrity"] if previous else None,
                 "receipts": receipts + [{**entry, "artifact_digest": manifest["digest"]}]}
        value["integrity"] = digest(value)
        verify_manifest(manifest)
        if previous:
            atomic_json(backup, previous, backup_temporary)
        atomic_json(state_path, value, state_temporary)
        return value
    finally:
        lock.unlink(missing_ok=True)


def preview_frames(spec):
    fps = spec["profile"]["fps"]
    last = frame_at(spec["profile"]["duration_seconds"], fps) - 1
    frames = {0, last}
    times = [scene[key] for scene in spec["scenes"] for key in ("start", "end")]
    for event in spec["events"]:
        duration = event.get("duration_seconds", 0)
        times += [event["at"], event["at"] + duration / 2, event["at"] + duration]
    for time in times:
        boundary = frame_at(time, fps)
        frames.update(frame for frame in (boundary - 1, boundary, boundary + 1) if 0 <= frame <= last)
    return sorted(frames)


def parse_loudness(stderr, allow_silence=False):
    # FFmpeg can print its final muxing summary after the loudnorm JSON object.
    metrics, _ = json.JSONDecoder().raw_decode(stderr[stderr.rindex("{"):])
    values = [float(metrics[key]) for key in ("input_i", "input_tp")]
    if not (allow_silence and values == [-math.inf, -math.inf]) and not all(math.isfinite(value) for value in values):
        raise ValueError("Nonfinite encoded loudness")
    return metrics


def check_media(path, spec, ffmpeg="ffmpeg", ffprobe="ffprobe", *, silent_brief=False):
    if silent_brief and spec["profile"]["narrated"]:
        raise ValueError("A narrated profile cannot use --silent-brief")
    probe_command = [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]
    result = subprocess.run(probe_command, capture_output=True, text=True, timeout=60, check=True)
    probe = json.loads(result.stdout)
    video = [s for s in probe["streams"] if s["codec_type"] == "video"]
    audio = [s for s in probe["streams"] if s["codec_type"] == "audio"]
    errors = []
    profile = spec["profile"]
    if len(video) != 1:
        errors.append("Expected exactly one video stream")
    else:
        stream = video[0]
        if (stream["width"], stream["height"]) != (profile["width"], profile["height"]):
            errors.append("Encoded dimensions differ from the spec")
        if abs(float(Fraction(stream["avg_frame_rate"])) - profile["fps"]) > 1e-6:
            errors.append("Encoded frame rate differs from the spec")
    if profile["narrated"] and not audio:
        errors.append("Narrated video has no audio stream")
    for stream in video + audio:
        start = float(stream.get("start_time", 0))
        end = start + float(stream.get("duration", probe["format"]["duration"]))
        if abs(start) > 0.1 or abs(end - profile["duration_seconds"]) > 0.1:
            errors.append(f"Stream {stream['index']} start/end differs by more than 0.1 seconds")
    decode_command = [ffmpeg, "-v", "error", "-xerror", "-nostdin", "-i", str(path),
                      "-map", "0:v", "-map", "0:a?", "-c:v", "rawvideo", "-c:a", "pcm_s16le", "-f", "null", "-"]
    decoded = subprocess.run(decode_command, capture_output=True, text=True, timeout=600)
    if decoded.returncode:
        errors.append("Full decode failed: " + decoded.stderr[-2000:])
    loudness = []
    for index, stream in enumerate(audio):
        command = [ffmpeg, "-hide_banner", "-nostdin", "-i", str(path), "-map", f"0:a:{index}",
                   "-af", "loudnorm=I=-18:TP=-3:LRA=11:dual_mono=false:print_format=json",
                   "-c:a", "pcm_s16le", "-f", "null", "-"]
        measured = subprocess.run(command, capture_output=True, text=True, timeout=600)
        try:
            metrics = parse_loudness(measured.stderr, allow_silence=silent_brief)
            values = [float(metrics[key]) for key in ("input_i", "input_tp")]
            if measured.returncode:
                raise ValueError("Nonfinite loudness or failed measurement")
            if values[1] > -2:
                errors.append(f"Audio {index} exceeds the default -2 dBTP ceiling")
            loudness.append({"stream": stream["index"], "input": metrics, "command": command})
        except (ValueError, KeyError):
            errors.append(f"Could not measure encoded loudness for audio {index}: {measured.stderr[-1000:]}")
    return {"valid": not errors, "errors": errors, "sha256": file_hash(path), "probe": probe,
            "probe_command": probe_command, "decode_command": decode_command,
            "decode_exit": decoded.returncode, "loudness": loudness,
            "pending": ["visual inspection", "perceptual listening", "content and cue alignment"]}


def editor_playback_inputs(timing, cut_files):
    preview = timing.get("editor_preview")
    require(isinstance(preview, dict), "Editor preview settings are required")
    timeline = logical_input_name(preview.get("timeline"))
    active = preview.get("active_inputs")
    require(isinstance(active, list) and bool(active), "Declare every active playback input")
    active_files = {logical_input_name(name) for name in active}
    require(len(active_files) == len(active) and timeline in active_files,
            "List the timeline and each active playback input exactly once")
    require(timeline not in cut_files, "Use a separate editor timeline")
    return active_files


def editor_cut_evidence(args, project):
    if args.stage != "rough":
        raise ValueError("Only rough review accepts an editor preview. This stage requires --video.")
    require(args.timing, "Ordinary rough review requires --timing")
    # Derive lexical names so a link cannot substitute another snapshot entry.
    logical_project = (args.project or args.plan.parent).absolute()
    plan_name = args.plan.absolute().relative_to(logical_project).as_posix()
    timing_name = args.timing.absolute().relative_to(logical_project).as_posix()
    manifest = read_json(args.editor_manifest)
    require(isinstance(manifest, dict) and manifest.get("project") == str(project),
            "Editor manifest belongs to a different project")
    entries = {item["path"]: item for item in manifest["entries"] if item["kind"] == "file"}
    for name in (plan_name, timing_name):
        require(name in entries, f"Snapshot missing the declared logical file: {name}")
    verify_manifest(manifest)

    def read_document(name):
        data = local_path(project, name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == entries[name]["sha256"],
                f"{name}: snapshot bytes changed")
        return json.loads(data)

    plan = read_document(plan_name)
    require(isinstance(plan, dict), "Expected a cut plan object")
    timing = read_document(timing_name)
    require(isinstance(timing, dict), "Expected a cut timing object")
    plan = check_plan(plan, project)
    cut_files = {plan_name, timing_name, Path(plan["production_document"]["path"]).as_posix()}
    overlay_names = phone_files(plan, "rough")
    required_files = cut_files | editor_playback_inputs(timing, cut_files) | set(overlay_names)
    missing = required_files - entries.keys()
    require(not missing, f"Snapshot missing declared cut or playback inputs: {', '.join(sorted(missing))}")
    overlays = phone_file_hashes(plan, project, "rough")
    require(all(sha == entries[name]["sha256"] for name, sha in overlays.items()),
            "Phone review files changed since the editor snapshot")
    return plan, build_editor_evidence(plan, timing, manifest["digest"], overlays=overlays)


def native_cut_evidence(args, project):
    require(args.stage in ("plan", "rough"), "Only rough review accepts an editor preview. This stage requires --video.")
    receipt = read_json(args.native_editor_receipt)
    require(isinstance(receipt, dict) and receipt.get("project") == str(project),
            "Expected a native editor receipt for this project")
    revision = text(receipt.get("revision"), "project-native revision")
    entries = receipt.get("files")
    require(isinstance(entries, dict), "Native editor receipt needs a file inventory")
    documents = set()
    input_versions = {}

    def resolve_input(name):
        logical_input_name(name)
        entry = entries.get(name)
        require(isinstance(entry, dict), f"{name}: missing from native editor receipt")
        # Resolve the logical project name ourselves. The receipt cannot redirect the read.
        resolved = (project / name).resolve(strict=True)
        require(str(resolved) == entry.get("resolved"), f"{name}: project-native input resolution changed")
        info = resolved.stat()
        require(stat.S_ISREG(info.st_mode), f"{name}: project-native input must be a regular file")
        version = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        return resolved, version

    def observe_input(name):
        path, version = resolve_input(name)
        input_versions.setdefault(name, version)
        return path

    def read_document(name):
        data = observe_input(name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == entries[name].get("sha256"), f"{name}: project-native input bytes changed")
        documents.add(name)
        return data

    def verify_bytes(name):
        require(file_hash(observe_input(name)) == entries[name].get("sha256"),
                f"{name}: project-native input bytes changed")

    logical_project = (args.project or args.plan.parent).absolute()
    plan_name = args.plan.absolute().relative_to(logical_project).as_posix()
    plan = json.loads(read_document(plan_name))
    require(isinstance(plan, dict), "Expected a cut plan object")
    reference = plan.get("production_document")
    require(isinstance(reference, dict), "Artifact needs path and sha256")
    check_plan(plan, project, native_document=read_document(reference.get("path")))
    review_files = set()
    if args.stage == "rough":
        require(args.timing, "Native rough review requires --timing")
        timing_name = args.timing.absolute().relative_to(logical_project).as_posix()
        timing = json.loads(read_document(timing_name))
        require(isinstance(timing, dict), "Expected a cut timing object")
        review_files = editor_playback_inputs(timing, documents) | set(phone_files(plan, "rough"))
    revision_bytes = read_document(receipt.get("revision_file"))
    require(revision_bytes.decode("utf-8").strip() == revision, "Live project-native revision differs from the receipt")
    require(set(entries) == documents | review_files,
            "Native editor receipt must cover the revision file, cut documents, active playback inputs and rough phone files")
    for name in sorted(review_files - documents):
        verify_bytes(name)
    receipt_digest = digest(receipt)
    if args.stage == "plan":
        evidence = {"native_revision": revision, "native_receipt_digest": receipt_digest}
    else:
        overlays = {name: entries[name]["sha256"] for name in phone_files(plan, "rough")}
        evidence = build_editor_evidence(plan, timing, receipt_digest, revision, overlays=overlays)
    # Recheck every input's bytes, then check for changes during either read pass.
    for name in entries:
        verify_bytes(name)
    for name, first_version in input_versions.items():
        _, current_version = resolve_input(name)
        require(current_version == first_version, f"{name}: project-native input changed during verification")
    return plan, evidence


def check_cut(args):
    project = (args.project or args.plan.parent).resolve()
    result = {"valid": True, "independent_cut_verdicts_verified": False, "cut_review_records_valid": False, "stage": args.stage,
              "scope": "Structural checks and recorded independent verdicts. Perception requires actual review."}
    if args.stage == "plan":
        if args.video or args.editor_manifest or args.sample_bundle or args.timing or args.reviews:
            raise ValueError("Plan-stage cut-check takes the frozen plan only")
    evidence = None
    if args.native_editor_receipt:
        plan, evidence = native_cut_evidence(args, project)
    elif args.editor_manifest and not args.sample_bundle:
        plan, evidence = editor_cut_evidence(args, project)
    else:
        plan = check_plan(read_json(args.plan), project)
    if args.stage == "plan":
        if args.native_editor_receipt:
            result.update(evidence)
        return result

    if args.sample_bundle:
        require(args.stage == "sample" and not args.timing, "Use --sample-bundle only at sample stage with timing in each entry")
        evidence = build_sample_bundle(plan, project, read_json(args.sample_bundle), args.ffmpeg, args.ffprobe)
    elif evidence is None:
        if args.stage == "sample" and "sample_excerpts" in plan:
            raise ValueError("The frozen split sample requires --sample-bundle with every excerpt")
        if not args.timing or not (args.video or args.editor_manifest):
            raise ValueError("Media-stage cut-check needs --timing and --video or a rough editor snapshot")
        timing = read_json(args.timing)
        if not isinstance(timing, dict):
            raise ValueError("Expected a cut timing object")
        evidence = build_evidence(plan, timing, args.video, args.stage, args.ffmpeg, args.ffprobe, project=project)
    result["evidence"] = evidence
    if args.reviews:
        verdict_bytes = args.reviews.read_bytes()
        check_reviews(plan, evidence, json.loads(verdict_bytes), video=args.video, project=project, ffmpeg=args.ffmpeg)
        result.update(independent_cut_verdicts_verified=True, cut_review_records_valid=True,
                      reviews_sha256=hashlib.sha256(verdict_bytes).hexdigest())
    else:
        result["pending"] = ["independent cut verdicts"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("project", type=Path)
    for name in ("preflight", "previews", "media-check", "media-probe"):
        command = sub.add_parser(name)
        command.add_argument("spec", type=Path)
        if name == "preflight":
            command.add_argument("--capabilities", type=Path)
            command.add_argument("--renderer-root", type=Path,
                                 help="Remotion project directory containing node_modules, "
                                      "absolute or relative to the spec's directory")
        if name in ("media-check", "media-probe"):
            command.add_argument("video", type=Path)
            command.add_argument("--silent-brief", action="store_true",
                                 help="Allow measured digital silence when the brief explicitly calls for silence")
        if name == "media-check":
            command.add_argument("--bridge-record", type=Path, required=True)
        if name != "previews":
            command.add_argument("--ffmpeg", default="ffmpeg")
            command.add_argument("--ffprobe", default="ffprobe")
    snap = sub.add_parser("snapshot")
    snap.add_argument("project", type=Path)
    snap.add_argument("--path", action="append", required=True)
    snap.add_argument("--plan", type=Path, required=True)
    snap.add_argument("--baseline", type=Path)
    rec = sub.add_parser("record")
    rec.add_argument("--state", type=Path, required=True)
    rec.add_argument("--manifest", type=Path, required=True)
    rec.add_argument("--entry", type=Path, required=True)
    cut = sub.add_parser("cut-check", help="Validate cut evidence and current independent verdicts")
    cut.add_argument("plan", type=Path)
    cut.add_argument("--stage", choices=("plan", "sample", "rough", "encoded"), required=True)
    cut.add_argument("--project", type=Path)
    candidate = cut.add_mutually_exclusive_group()
    candidate.add_argument("--video", type=Path)
    candidate.add_argument("--sample-bundle", type=Path, help="Frozen split-sample files and per-excerpt timing")
    candidate.add_argument("--editor-manifest", type=Path, help="Current snapshot for a playable rough editor timeline")
    candidate.add_argument("--native-editor-receipt", type=Path, help="Project-native snapshot for plan freeze or rough editor review")
    cut.add_argument("--timing", type=Path)
    cut.add_argument("--reviews", type=Path)
    cut.add_argument("--ffmpeg", default="ffmpeg")
    cut.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()
    try:
        if args.command == "init":
            result = initialize(args.project.resolve())
        elif args.command == "snapshot":
            result = snapshot(args.project.resolve(), args.path, read_json(args.plan),
                              read_json(args.baseline) if args.baseline else None)
        elif args.command == "record":
            result = record(args.state, read_json(args.manifest), read_json(args.entry))
        elif args.command == "cut-check":
            result = check_cut(args)
        else:
            spec = read_json(args.spec)
            errors = validate_spec(spec, args.spec.parent)
            if errors:
                raise ValueError("; ".join(errors))
            media_options = {"silent_brief": True} if getattr(args, "silent_brief", False) else {}
            if args.command == "preflight":
                result = preflight(args.spec.parent.resolve(), spec,
                                   read_json(args.capabilities) if args.capabilities else {}, args.ffmpeg, args.ffprobe,
                                   renderer_root=args.renderer_root)
            elif args.command == "previews":
                result = {"frames": preview_frames(spec), "scope": "sample plan, not playback evidence"}
            elif args.command == "media-probe":
                result = check_media(args.video, spec, args.ffmpeg, args.ffprobe, **media_options)
                result["scope"] = ("Technical-only media diagnostics; not a production gate. "
                                   "Bridge mapping/reviews still required via media-check.")
            else:
                bridge = read_json(args.bridge_record)
                gate = check_record(bridge, args.spec.parent, "encoded", args.ffmpeg,
                                    args.ffprobe, expected_video=args.video)
                mapping_errors = check_spec_mapping(bridge, spec) if gate["valid"] else []
                if not gate["valid"] or mapping_errors:
                    result = {"valid": False, "errors": gate["errors"] + mapping_errors, "bridge_gate": gate}
                else:
                    result = check_media(args.video, spec, args.ffmpeg, args.ffprobe, **media_options)
                    result["bridge_gate"] = gate
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 1 if result.get("valid") is False or result.get("ready_to_attempt") is False else 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
