"""Validate the plan and bind cut-review evidence to decoded frames and actual media."""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
from fractions import Fraction
from itertools import groupby
from pathlib import Path

from scene_bridge import artifact, file_hash, integer, probe_video, project_path, require, text


LAPTOP_PHASES = ("closed", "moving", "open", "teaching_handoff")
OPENING_FIELDS = ("definition", "objective", "walkthrough")
COMPREHENSION_FIELDS = ("actor", "choice", "consequence")
FULL_STAGES = ("rough", "encoded")
MIN_FULL_COMPOSITIONS = 6


def fields(record, names, label):
    require(isinstance(record, dict), f"{label}: expected an object")
    for name in names:
        text(record.get(name), f"{label}.{name}")


def identity(record, field, label):
    fields(record, (field,), label)
    require(record[field] == record[field].strip(), f"{label}.{field}: remove surrounding whitespace")


def includes_opening(plan, excerpt=None):
    return plan["format"] != "visual-study" and (excerpt is None or plan["sample_excerpts"][excerpt]["opening"])


def needs_narration_comprehension(plan):
    return plan["format"] != "visual-study" and plan["audio"] == "narrated" and plan["scope"] == "full"


def sample_checks(plan):
    return {key for key, check in plan.get("targeted_checks", {}).items()
            if plan["scope"] == "sample" or check["include_in_sample"]}


def logical_input_name(name):
    text(name, "project-relative input path")
    path = Path(name)
    require(not path.anchor and bool(path.parts) and ".." not in path.parts and path.as_posix() == name
            and all(part.casefold() != ".git" for part in path.parts),
            f"Expected a canonical project-relative input path: {name}")
    return name


def native_export_path(name):
    path = Path(logical_input_name(name))
    if os.name == "nt":
        require(all(part == part.rstrip(" .") and not Path(part).is_reserved()
                    and not any(ord(char) < 32 or char in '<>:"|?*' for char in part) for part in path.parts),
                f"Expected a canonical project-relative input path: {name}")
    return path


def check_phone_files(names):
    require(isinstance(names, list), "List the separate files used for phone review")
    paths = [native_export_path(name) for name in names]
    require(len(paths) == len(set(paths)), "List each phone review file once")


def phone_files(plan, stage, excerpt=None):
    if excerpt is not None:
        return plan["sample_excerpts"][excerpt].get("phone_review_files", [])
    return plan.get("phone_review_files", {}).get(stage, [])


def phone_file_hashes(plan, project, stage, excerpt=None):
    names = phone_files(plan, stage, excerpt)
    require(not names or project is not None, "Supply the project for phone review files")
    return {name: file_hash(project_path(project, name)) for name in names}


def check_sample_plan(plan, project, scenes, *, native=False):
    if "sample_handoff_scene" in plan:
        require(plan["sample_handoff_scene"] in scenes, "A sample handoff must name a planned scene")
    if "sample_excerpts" not in plan:
        return
    clips = plan["sample_excerpts"]
    require(isinstance(clips, dict) and len(clips) >= 2 and "sample_handoff_scene" not in plan,
            "Freeze a separate assignment for each file of a split sample")
    paths = set()
    assigned = set()
    openings = 0
    for name, clip in clips.items():
        text(name, "sample excerpt ID")
        fields(clip, ("video",), name)
        check_phone_files(clip.get("phone_review_files", []))
        # Native plans name future exports. The staged bundle verifies the real files.
        path = native_export_path(clip["video"]) if native else project_path(project, clip["video"])
        require(path not in paths, f"{name}: excerpts require distinct planned files")
        require(not any(path.is_relative_to(other) or other.is_relative_to(path) for other in paths),
                f"{name}: excerpt files must not contain one another")
        paths.add(path)
        require(type(clip.get("opening")) is bool, f"{name}: declare whether this excerpt carries the lesson opening")
        openings += clip["opening"]
        checks = clip.get("checks")
        require(isinstance(checks, list) and all(isinstance(key, str) for key in checks)
                and len(checks) == len(set(checks)) and assigned.isdisjoint(checks),
                f"{name}: assign each sample check to exactly one excerpt")
        assigned.update(checks)
        if "handoff_scene" in clip:
            require(clip["handoff_scene"] in scenes, f"{name}: invalid excerpt handoff scene")
    require(openings == int(plan["format"] != "visual-study"), "Assign the lesson opening to exactly its own excerpt")
    require(assigned == sample_checks(plan), "Frozen excerpt assignments must cover exactly the planned sample checks")


def check_plan(plan, project, *, native_document=None):
    require(isinstance(plan, dict) and type(plan.get("schema_version")) is int
            and plan["schema_version"] == 1, "Expected cut plan schema_version 1")
    for field in ("writer_id", "director_id"):
        identity(plan, field, "plan")
    require(plan["writer_id"] != plan["director_id"], "The scene director must be a non-author")
    require(plan.get("format") in ("lesson", "jeffrit-chalk", "visual-study"), "Select the brief's format")
    require(plan.get("scope") in ("full", "sample"), "Select full or sample scope")
    require(plan.get("audio") in ("narrated", "sound", "silent"), "Select the brief's audio mode")
    if "sound_effects_required" in plan:
        require(type(plan["sound_effects_required"]) is bool, "sound_effects_required must be a boolean")
        require(plan["audio"] != "silent" or not plan["sound_effects_required"], "A silent brief cannot require effects")
    if needs_narration_comprehension(plan):
        fields(plan.get("comprehension_questions"), COMPREHENSION_FIELDS, "narration comprehension questions")
    reference = plan.get("production_document")
    if native_document is None:
        document = artifact(project, reference)
    else:
        require(hashlib.sha256(native_document).hexdigest() == reference.get("sha256"),
                f"Stale artifact: {reference['path']}")
    scenes = plan.get("scenes")
    require(isinstance(scenes, list) and bool(scenes), "Plan the visible shots and actions")
    identifiers = set()
    previous = None
    for scene in scenes:
        fields(scene, ("id", "composition", "purpose", "action"), "scene")
        require(scene["id"] not in identifiers, f"Duplicate scene {scene['id']}")
        identifiers.add(scene["id"])
        composition = scene["composition"].strip().casefold()
        if plan["format"] == "jeffrit-chalk":
            require(composition != previous, "Combine adjacent beats that hold the same composition")
        previous = composition
    if plan["scope"] == "full":
        compositions = {scene["composition"].strip().casefold() for scene in scenes}
        if plan["format"] == "jeffrit-chalk":
            require(len(compositions) >= MIN_FULL_COMPOSITIONS,
                    "A full chalk cut needs at least six materially distinct compositions")
        require(plan.get("resolution_scene") in identifiers, "Freeze the full cut's intended resolution scene")
    targeted = plan.get("targeted_checks", {})
    require(isinstance(targeted, dict), "Plan targeted_checks must be an object keyed by check ID")
    scene_order = [scene["id"] for scene in scenes]
    for identifier, check in targeted.items():
        text(identifier, "targeted check ID")
        fields(check, ("expected",), identifier)
        integer(check.get("occurrence"), f"{identifier}.occurrence", 1)
        require(check.get("kind") in ("geometry", "transition"), f"{identifier}: use geometry or transition")
        occurrence = check.get("scene_ids")
        require(isinstance(occurrence, list) and len(occurrence) in (1, 2)
                and all(scene_id in scene_order for scene_id in occurrence),
                f"{identifier}: identify the planned occurrence by scene_ids")
        if len(occurrence) == 2:
            require(check["kind"] == "transition" and scene_order.index(occurrence[1]) == scene_order.index(occurrence[0]) + 1,
                    f"{identifier}: a planned join needs two adjacent scenes in order")
        if plan["scope"] == "full" or "include_in_sample" in check:
            require(type(check.get("include_in_sample")) is bool, f"{identifier}: set include_in_sample to true or false")
    check_sample_plan(plan, project, identifiers, native=native_document is not None)
    overlays = plan.get("phone_review_files", {})
    stages = set(FULL_STAGES) if plan["scope"] == "full" else set()
    if "sample_excerpts" not in plan:
        stages.add("sample")
    require(isinstance(overlays, dict) and overlays.keys() <= stages,
            "Assign phone review files to an applicable stage or a named sample excerpt")
    for names in overlays.values():
        check_phone_files(names)
    if plan["format"] != "visual-study":
        opening = plan.get("opening")
        fields(opening, ("mechanism", "action"), "opening")
        require(opening.get("walkthrough_scene") in identifiers, "Freeze the lesson's walkthrough scene")
        content = document.read_text(encoding="utf-8") if native_document is None else native_document.decode("utf-8")
        lines = content.splitlines()
        positions = {}
        for key in OPENING_FIELDS:
            citation = opening.get(key)
            fields(citation, ("quote",), f"opening.{key}")
            line = integer(citation.get("line"), f"opening.{key}.line", 1)
            require(line <= len(lines) and citation["quote"] in lines[line - 1],
                    f"opening.{key}: quote must match the cited production-document line")
            column = lines[line - 1].index(citation["quote"])
            if key != "walkthrough":
                column += len(citation["quote"])
            positions[key] = (line, column)
        require(max(positions["definition"], positions["objective"]) <= positions["walkthrough"],
                "Teach the mechanism and state the objective before the walkthrough")
    if plan["format"] == "jeffrit-chalk":
        fields(plan.get("laptop_intro"), LAPTOP_PHASES, "physical laptop intro plan")
    return plan


def ordered_frames(values, length, limit, label):
    require(isinstance(values, list) and len(values) == length, f"{label}: expected {length} frame indexes")
    for value in values:
        integer(value, f"{label} frame")
    require(values == sorted(set(values)) and values[-1] < limit,
            f"{label}: use strictly increasing frame indexes within the allowed interval")
    return values


def transition_window(values, frame_count, label):
    start, end = ordered_frames(values, 2, frame_count, label)
    require(end - start >= 2, f"{label}: transition evidence needs at least three consecutive frames")
    return start, end


def match_check_ids(record, planned, label):
    require(isinstance(record, dict), f"{label} must be an object keyed by check ID")
    missing = sorted(planned.keys() - record.keys())
    unexpected = sorted(record.keys() - planned.keys())
    require(not missing, f"{label} missing planned check IDs: {', '.join(missing)}")
    require(not unexpected, f"{label} has unexpected check IDs: {', '.join(unexpected)}")


def excerpt_windows(timing, plan, frame_count, required):
    rows = timing.get("excerpt_scenes", [])
    require(isinstance(rows, list) and (rows or not required), "Provide excerpt_scenes for the sample's planned scene evidence")
    scene_ids = {scene["id"] for scene in plan["scenes"]}
    windows = {}
    last_end = 0
    for row in rows:
        fields(row, ("id",), "excerpt scene")
        identifier = row["id"]
        require(identifier in scene_ids and identifier not in windows, f"Unknown or duplicate excerpt scene {identifier}")
        start = integer(row.get("start"), f"{identifier}.start", last_end)
        end = integer(row.get("end"), f"{identifier}.end", start + 1)
        require(end <= frame_count, f"{identifier}: excerpt scene exceeds the sample")
        windows[identifier] = (start, end)
        last_end = end
    return windows


def applicable_checks(plan, stage, excerpt):
    planned = plan.get("targeted_checks", {})
    if stage in FULL_STAGES:
        return planned
    assigned = sample_checks(plan) if excerpt is None else plan["sample_excerpts"][excerpt]["checks"]
    return {key: planned[key] for key in assigned}


def check_targeted_timing(planned, timing, frame_count, windows):
    timing_by_id = timing.get("targeted_checks", {})
    match_check_ids(timing_by_id, planned, "timing targeted_checks")
    occurrences = {}
    bound = {}
    for identifier, check in planned.items():
        if check["kind"] == "geometry":
            frames = ordered_frames(timing_by_id[identifier], 1, frame_count, identifier)
        else:
            frames = list(transition_window(timing_by_id[identifier], frame_count, identifier))
        occurrence = check["scene_ids"]
        require(all(scene in windows for scene in occurrence), f"{identifier}: missing occurrence scene window")
        first, last = windows[occurrence[0]], windows[occurrence[-1]]
        require(first[0] <= frames[0] and frames[-1] < last[1], f"{identifier}: frames outside the planned occurrence")
        if len(occurrence) == 2:
            require(first[1] == last[0] and frames[0] < last[0] <= frames[-1],
                    f"{identifier}: transition must cross its planned join")
        sequence = occurrences.setdefault(tuple(occurrence), {})
        event = check["occurrence"]
        start, end = sequence.get(event, (frames[0], frames[-1]))
        sequence[event] = (min(start, frames[0]), max(end, frames[-1]))
        bound[identifier] = {"kind": check["kind"], "expected": check["expected"], "scene_ids": occurrence,
                             "occurrence": event, "frames": frames}
    for scene_ids, sequence in occurrences.items():
        last_end = -1
        for event, (start, end) in sorted(sequence.items()):
            require(start > last_end, f"{scene_ids} occurrence {event}: distinct events must have separate windows in order")
            last_end = end
    return bound


def check_timing(plan, timing, stage, frame_count, excerpt=None):
    require(isinstance(timing, dict), "Cut timing is required")
    frames = set()
    actions = []
    joins = set()
    geometry = timing.get("geometry_frames", [])
    require(isinstance(geometry, list), "geometry_frames must be an array")
    if geometry:
        ordered_frames(geometry, len(geometry), frame_count, "geometry evidence")
    windows = timing.get("transition_windows", [])
    require(isinstance(windows, list), "transition_windows must be an array")
    transitions = {transition_window(window, frame_count, "consecutive transition window") for window in windows}
    scene_windows = {}
    planned_checks = applicable_checks(plan, stage, excerpt)
    opening_required = includes_opening(plan, excerpt)
    if opening_required:
        opening = timing.get("opening")
        require(isinstance(opening, dict), "Teaching opening timing is required")
        walkthrough = integer(opening.get("walkthrough"), "walkthrough frame")
        require(walkthrough < frame_count, "Walkthrough onset must be in the cut")
        joins.add(walkthrough)
        for key in ("definition", "objective"):
            # These are inclusive evidence ranges, so their last frame precedes the walkthrough.
            frames.update(ordered_frames(opening.get(key), 2, walkthrough, f"opening {key}"))
        first_action = ordered_frames(opening.get("first_action"), 2, walkthrough + 1, "opening meaningful action")
        actions.append(first_action)
    if opening_required and plan["format"] == "jeffrit-chalk":
        laptop = ordered_frames(timing.get("laptop_intro"), 4, frame_count, "physical laptop intro and handoff")
        require(laptop[-1] <= walkthrough, "Laptop opening must hand off by the walkthrough onset")
        actions.append(laptop[:3])
        joins.add(laptop[-1])

    if stage in FULL_STAGES:
        scenes = timing.get("scenes")
        require(isinstance(scenes, list) and len(scenes) == len(plan["scenes"]),
                "Cut timing must cover every planned scene")
        next_start = 0
        for scene, shot in zip(scenes, plan["scenes"]):
            require(isinstance(scene, dict) and scene.get("id") == shot["id"],
                    "Cut scene IDs and order must match the frozen plan")
            start, end = scene.get("start"), scene.get("end")
            identifier = shot["id"]
            integer(start, f"{identifier}.start")
            integer(end, f"{identifier}.end", start + 2)
            require(start == next_start and end <= frame_count, f"{identifier}: gap, overlap or out-of-cut window")
            next_start = end
            scene_windows[identifier] = (start, end)
            action = ordered_frames(scene.get("action"), 2, frame_count, f"{identifier}.action")
            inside = start <= action[0] and action[1] < end
            arrival_cut = action == [start - 1, start]
            opening_cut = start == 0 and action == [end - 1, end]
            require(inside or arrival_cut or opening_cut, f"{identifier}: action evidence falls outside its scene or exact cut")
            actions.append(action)
            frames.update((start, end - 1))
            if start:
                joins.add(start)
        require(next_start == frame_count, "Scene windows must cover through the last frame")
        resolution_scene = plan["resolution_scene"]
    else:
        clip = plan["sample_excerpts"][excerpt] if excerpt is not None else {}
        resolution_scene = clip.get("handoff_scene") if excerpt is not None else plan.get("sample_handoff_scene")
        scene_windows = excerpt_windows(timing, plan, frame_count, required=planned_checks or resolution_scene or opening_required)
        previous_end = None
        for start, end in scene_windows.values():
            if previous_end is not None:
                joins.add(start)
                if previous_end < start:
                    # Include the last picture before the unmapped interval and the next scene's first picture.
                    transitions.add((previous_end - 1, start))
            previous_end = end
    if opening_required:
        anchor = plan["opening"]["walkthrough_scene"]
        require(anchor in scene_windows, f"{anchor}: supply the frozen walkthrough scene window")
        start, end = scene_windows[anchor]
        require(start <= walkthrough < end, f"The walkthrough onset must be in the frozen walkthrough scene {anchor}")
    if resolution_scene is not None:
        require(resolution_scene in scene_windows, "The frozen resolution scene needs a window on this cut")
        start, end = scene_windows[resolution_scene]
        editorial_frame = integer(timing.get("resolution_frame"), "resolution frame", start)
        require(editorial_frame < end, "The resolution frame must be in the frozen resolution scene")
    else:
        editorial_frame = walkthrough if opening_required else frame_count - 1
    frames.add(editorial_frame)
    targeted = check_targeted_timing(planned_checks, timing, frame_count, scene_windows)
    targeted_windows = {tuple(check["frames"]) for check in targeted.values() if check["kind"] == "transition"}
    for join in joins:
        require(0 < join < frame_count - 1, "Join evidence needs a frame on each side")
        transitions.add((join - 1, join + 1))
    for start, end in transitions | targeted_windows:
        frames.update(range(start, end + 1))
    frames.update(geometry)
    frames.update(check["frames"][0] for check in targeted.values() if check["kind"] == "geometry")
    for action in actions:
        frames.update(action)
    return sorted(frames), actions, geometry, [list(window) for window in sorted(transitions)], targeted, editorial_frame


def decoded_samples(video, indexes, ffmpeg):
    if not indexes:
        return {}
    runs = []
    for index in indexes:
        if runs and runs[-1][1] + 1 == index:
            runs[-1][1] = index
        else:
            runs.append([index, index])
    selection = "+".join(f"between(n\\,{start}\\,{end})" for start, end in runs)
    command = [ffmpeg, "-v", "error", "-nostdin", "-i", str(video), "-map", "0:v:0",
               "-vf", f"select={selection}", "-fps_mode", "passthrough", "-enc_time_base:v", "-1",
               "-threads:v", "1", "-f", "framehash", "-hash", "sha256", "-"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if result.returncode and "Invalid time base: -1" in result.stderr:
        # New FFmpeg releases spell the input stream's original time base "demux".
        command[command.index("-enc_time_base:v") + 1] = "demux"
        result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    result.check_returncode()
    time_base = None
    samples = []
    for line in result.stdout.splitlines():
        if line.startswith("#tb 0:"):
            time_base = Fraction(line.split(":", 1)[1].strip())
        if line.startswith("0,"):
            _, _, pts, _, _, digest = (part.strip() for part in line.split(","))
            require(time_base is not None, "Could not read the decode time base")
            samples.append({"seconds": float(time_base * int(pts)), "sha256": digest})
    require(len(samples) == len(indexes), "Could not decode every requested evidence frame")
    return dict(zip(indexes, samples))


def presentation_span(video, stream, ffprobe):
    index = stream["index"]
    message = f"Cannot establish the presentation interval of stream {index}; provide a timed review export"
    try:
        time_base = Fraction(stream["time_base"])
    except (KeyError, ValueError, ZeroDivisionError) as error:
        raise ValueError(message) from error
    require(time_base > 0, message)
    if type(stream.get("start_pts")) is int and type(stream.get("duration_ts")) is int and stream["duration_ts"] > 0:
        start = stream["start_pts"] * time_base
        return start, start + stream["duration_ts"] * time_base

    # Some containers omit per-stream durations. Use decoded presentation times,
    # not the container duration or a nominal rate that could hide an audio tail.
    probe = subprocess.run([ffprobe, "-v", "error", "-select_streams", str(index), "-show_frames", "-show_entries",
                            "frame=best_effort_timestamp,duration,pkt_duration,nb_samples", "-of", "json", str(video)],
                           capture_output=True, timeout=120, check=True)
    frames = json.loads(probe.stdout).get("frames", [])
    require(frames and not probe.stderr.strip(), message)
    spans = []
    for frame in frames:
        pts = frame.get("best_effort_timestamp")
        require(type(pts) is int, message)
        start = pts * time_base
        if stream["codec_type"] == "audio":
            rate = int(stream.get("sample_rate", 0))
            count = frame.get("nb_samples")
            require(rate > 0 and type(count) is int and count > 0, message)
            duration = Fraction(count, rate)
        else:
            ticks = frame.get("duration") or frame.get("pkt_duration")
            require(type(ticks) is int and ticks > 0, message)
            duration = ticks * time_base
        spans.append((start, start + duration))
    return min(start for start, _ in spans), max(end for _, end in spans)


def check_stream_coverage(video, ffprobe):
    probe = subprocess.run([ffprobe, "-v", "error", "-show_entries",
                            "stream=index,codec_type,start_pts,duration_ts,time_base,sample_rate", "-of", "json", str(video)],
                           capture_output=True, timeout=60, check=True)
    streams = json.loads(probe.stdout)["streams"]
    picture = next((stream for stream in streams if stream["codec_type"] == "video"), None)
    require(picture is not None, "The cut has no picture for playback")
    first, end = presentation_span(video, picture, ffprobe)
    audio = {}
    for stream in streams:
        if stream["codec_type"] == "audio":
            start, stop = presentation_span(video, stream, ffprobe)
            index = stream["index"]
            require(first <= start and stop <= end,
                    f"Audio stream {index} extends outside the picture presentation interval; align or trim the export before playback review")
            audio[index] = [str(start), str(stop)]
    return {"picture_span_seconds": [str(first), str(end)], "audio_span_seconds": audio,
            "audio_streams": list(audio), "has_audio": bool(audio)}


def build_evidence(plan, timing, video, stage, ffmpeg, ffprobe, excerpt=None, *, project=None):
    require(stage in ("sample", *FULL_STAGES), "Unknown cut review stage")
    require(stage == "sample" or plan["scope"] == "full", "Full cut review requires a full plan")
    video_sha256 = file_hash(video)
    metadata = probe_video(video, ffprobe)
    metadata.update(check_stream_coverage(video, ffprobe))
    require(plan["audio"] == "silent" or metadata["has_audio"], "The cut has no audio stream for required listening")
    indexes, actions, geometry, transitions, targeted, editorial_frame = check_timing(plan, timing, stage, metadata["frame_count"], excerpt)
    samples = decoded_samples(video, indexes, ffmpeg)
    require(all(len({samples[index]["sha256"] for index in action}) == len(action) for action in actions),
            "An action's encoded evidence repeats identical frames; cite its visible change")
    require(file_hash(video) == video_sha256, "Video changed during evidence capture")
    scene_seconds = {}
    for scene in timing["scenes"] if stage in FULL_STAGES else []:
        end = scene["end"]
        end_seconds = (samples[end]["seconds"] if end < metadata["frame_count"]
                       else samples[end - 1]["seconds"] + 1 / metadata["fps"])
        scene_seconds[scene["id"]] = end_seconds - samples[scene["start"]]["seconds"]
    evidence = {"stage": stage, "video_sha256": video_sha256, "media": metadata, "editorial_frame": editorial_frame,
                "timing": timing, "samples": samples, "scene_seconds": scene_seconds,
                "geometry_frames": geometry, "transition_windows": transitions}
    if targeted:
        evidence["targeted_checks"] = targeted
    if excerpt is not None:
        evidence["excerpt_id"] = excerpt
    overlays = phone_file_hashes(plan, project, stage, excerpt)
    if overlays:
        evidence["phone_review_files"] = overlays
    return bind_evidence(plan, evidence)


def build_sample_bundle(plan, project, bundle, ffmpeg, ffprobe):
    assignments = plan.get("sample_excerpts")
    require(assignments and isinstance(bundle, dict) and set(bundle) == set(assignments),
            "Sample bundle must contain exactly the frozen excerpt IDs")
    clips = {}
    media_hashes = set()
    for name, assignment in assignments.items():
        entry = bundle[name]
        require(isinstance(entry, dict), f"{name}: supply the excerpt's video and timing")
        video = entry.get("video")
        require(isinstance(video, dict) and video.get("path") == assignment["video"],
                f"{name}: file differs from the frozen excerpt assignment")
        path = artifact(project, video)
        require(video["sha256"] not in media_hashes, "Split sample excerpts must have distinct media bytes")
        media_hashes.add(video["sha256"])
        clip = build_evidence(plan, entry.get("timing"), path, "sample", ffmpeg, ffprobe, excerpt=name, project=project)
        require(clip["video_sha256"] == video["sha256"], f"{name}: excerpt changed during capture")
        clips[name] = clip
    # An earlier clip can change while a later clip is being decoded.
    for name, entry in bundle.items():
        artifact(project, entry["video"])
        require(phone_file_hashes(plan, project, "sample", name) == clips[name].get("phone_review_files", {}),
                f"{name}: phone review files changed during sample capture")
    return bind_evidence(plan, {"stage": "sample", "excerpts": clips})


def build_editor_evidence(plan, timing, manifest_digest, native_revision=None, *, overlays=None):
    require(plan["scope"] == "full", "Rough editor review requires a full plan")
    preview = timing.get("editor_preview")
    fields(preview, ("composition", "timeline"), "editor preview")
    frame_count = integer(preview.get("frame_count"), "editor frame count", 1)
    fps = preview.get("fps")
    require(type(fps) in (int, float) and math.isfinite(fps) and fps > 0, "Positive editor fps required")
    has_audio = preview.get("has_audio", True if plan["audio"] != "silent" else None)
    require(type(has_audio) is bool and (has_audio or plan["audio"] == "silent"),
            "Declare whether the editor preview actually delivers sound-enabled output")
    frames, actions, geometry, transitions, targeted, editorial_frame = check_timing(plan, timing, "rough", frame_count)
    evidence = {
        "stage": "rough", "editor_manifest_digest": manifest_digest,
        "media": {"frame_count": frame_count, "fps": fps, "has_audio": has_audio},
        "timing": timing, "inspection_frames": frames, "editor_actions": actions, "editorial_frame": editorial_frame,
        "scene_seconds": {scene["id"]: (scene["end"] - scene["start"]) / fps for scene in timing["scenes"]},
        "geometry_frames": geometry, "transition_windows": transitions, "targeted_checks": targeted,
    }
    if native_revision is not None:
        evidence["native_revision"] = native_revision
    if overlays:
        evidence["phone_review_files"] = overlays
    return bind_evidence(plan, evidence)


def bind_evidence(plan, evidence):
    bound = json.dumps({"plan": plan, "evidence": evidence}, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return {**evidence, "candidate_digest": hashlib.sha256(bound.encode()).hexdigest()}


def review_frames(observation, frame_count, label):
    fields(observation, ("observation",), label)
    frames = observation.get("frames")
    require(isinstance(frames, list) and 1 <= len(frames) <= 2,
            f"{label}: cite one frame or an inclusive frame range")
    return ordered_frames(frames, len(frames), frame_count, label)


def check_targeted_reviews(review, evidence):
    frame_count = evidence["media"]["frame_count"]
    planned = evidence.get("targeted_checks", {})
    observations_by_id = review.get("targeted_checks", {})
    match_check_ids(observations_by_id, planned, "technical review targeted_checks")
    for identifier, observation in observations_by_id.items():
        frames = review_frames(observation, frame_count, identifier)
        require(frames == planned[identifier]["frames"], f"{identifier}: reviewer frames must match the cut timing")
    for key, expected in (("geometry_checks", [[frame] for frame in evidence["geometry_frames"]]),
                          ("transition_checks", evidence["transition_windows"])):
        observations = review.get(key)
        require(isinstance(observations, list), f"technical: {key} must be an array")
        actual = [review_frames(observation, frame_count, key) for observation in observations]
        if sorted(actual) != expected:
            missing = [frames for frames in expected if frames not in actual]
            raise ValueError(f"technical: {key} must cover every required frame or window; missing {missing}")
    if not (planned or evidence["geometry_frames"] or evidence["transition_windows"]):
        frames = review_frames(review.get("frame_observation"), frame_count, "technical frame observation")
        require(len(frames) == 1, "Technical must cite one inspected frame for its artifact observation")


def check_observed_opening(plan, evidence, beginner, video, ffmpeg):
    frame_count = evidence["media"]["frame_count"]
    opening = evidence["timing"]["opening"]
    require(beginner.get("answered_before_brief") is True, "Record the beginner's first response before the brief")
    source = "editor" if "editor_manifest_digest" in evidence else "encoded"
    modality = f"heard_{source}_speech" if plan["audio"] == "narrated" else f"read_{source}_picture"
    require(beginner.get("opening_source") == modality, "Required opening listening or visible-text review is pending")
    fields(beginner.get("definition"), ("plain_language",), "beginner definition")
    handoff = opening["walkthrough"]
    for key, window in (("definition", opening["definition"]), ("objective", opening["objective"]),
                        ("first_action", opening["first_action"]), ("walkthrough_handoff", [handoff - 1, handoff + 1])):
        frames = review_frames(beginner.get(key), frame_count, f"beginner {key}")
        require(window[0] <= frames[0] <= frames[-1] <= window[-1], f"beginner {key}: cite its actual opening frames")
    frames = beginner["first_action"]["frames"]
    require(len(frames) == 2, "beginner first_action: cite distinct before and after frames")
    if "video_sha256" in evidence:
        samples = {int(index): sample for index, sample in evidence["samples"].items()}
        missing = [frame for frame in frames if frame not in samples]
        if missing:
            require(video is not None and file_hash(video) == evidence["video_sha256"],
                    "Supply the exact rendered candidate for the reviewer's opening frames")
            samples.update(decoded_samples(video, missing, ffmpeg))
            require(file_hash(video) == evidence["video_sha256"], "Video changed during opening review")
        require(samples[frames[0]]["sha256"] != samples[frames[1]]["sha256"],
                "The reviewer's opening action frames show identical pictures")


def check_playback(plan, evidence, reviews):
    playback = reviews["playback"]
    frame_count = evidence["media"]["frame_count"]
    has_audio = evidence["media"]["has_audio"]
    span = [0, frame_count - 1] if frame_count > 1 else [0]
    separate = playback.get("coverage") == "separate_review"
    technical = reviews.get("technical", {})
    if not has_audio:
        require("listening_check" not in playback and "sync_check" not in technical,
                "Omit listening and audio sync checks for trackless video")
    if (separate and has_audio) or "sync_check" in technical:
        sync = technical.get("sync_check")
        review_frames(sync, frame_count, "technical sync check")
        require(sync.get("aligned") is True, "Verify picture and sound timing on this candidate")
    if separate:
        require("played_frames" not in playback and "playback_observation" not in playback,
                "Omit continuous playback fields for separate review")
        fields(reviews["visual"], ("inspection_method",), "visual")
        if has_audio:
            heard = review_frames(playback.get("listening_check"), frame_count, "independent listening")
            require(heard == span, "Listen to the full candidate mix, including joins and ending")
        else:
            review_frames(playback.get("visual_check"), frame_count, "trackless motion review")
    else:
        coverage = "continuous_1x_picture_and_sound" if has_audio else "continuous_1x_picture"
        require(playback.get("coverage") == coverage, "Required visual review or listening is pending")
        frames = ordered_frames(playback.get("played_frames"), len(span), frame_count, "played_frames")
        require(frames == span, "Claimed continuous playback must cover the first through the last frame")
        review_frames(playback.get("playback_observation"), frame_count, "continuous playback observation")
    if evidence["stage"] == "encoded" and "video_sha256" in evidence:
        require(playback.get("export_sha256") == evidence["video_sha256"], "Identify the exact reviewed export")
    if plan["audio"] == "silent" and has_audio:
        streams = evidence["media"].get("audio_streams", [])
        if len(streams) > 1 or "silence_checks" in playback:
            checks = playback.get("silence_checks")
            require(isinstance(checks, dict) and streams and set(checks) == {str(i) for i in streams},
                    "Supply a sound-enabled silence check for each probed audio stream index")
            observations = checks.values()
        else:
            observations = [playback.get("silence_check")]
        for silence in observations:
            require(review_frames(silence, frame_count, "sound-enabled silence check") == span
                    and silence.get("confirmed_silent") is True, "Confirm silence over the complete sound-enabled playback")
    if plan["audio"] == "sound":
        heard = playback.get("audible_content")
        review_frames(heard, frame_count, "audible content")
        require(heard.get("heard_expected_sound") is True, "Playback Reviewer must hear the sound called for by the brief")
    if evidence["stage"] not in FULL_STAGES or plan["audio"] == "silent":
        return
    if needs_narration_comprehension(plan):
        require(playback.get("answered_before_brief") is True, "Record the listener's first response before the brief")
        review_frames(playback.get("narration_continuity"), frame_count, "assembled narration continuity")
        answers = playback.get("comprehension_answers")
        match_check_ids(answers, dict.fromkeys(COMPREHENSION_FIELDS), "narration comprehension answers")
        for key in COMPREHENSION_FIELDS:
            answer = answers[key]
            review_frames(answer, frame_count, f"narration comprehension {key}")
            require(answer.get("question") == plan["comprehension_questions"][key],
                    f"narration comprehension {key}: answer the frozen question")
    if plan["format"] == "jeffrit-chalk" or plan.get("sound_effects_required"):
        require(playback.get("sound_effects_accepted") is True, "Playback Reviewer must accept the sound-effects pass")
        cues = playback.get("sound_effects")
        require(isinstance(cues, list) and bool(cues), "Document a listening pass for the sound effects")
        for cue in cues:
            fields(cue, ("observation",), "sound effect")
            ordered_frames(cue.get("frames"), 2, frame_count, "sound-effect interval")


def check_reviews(plan, evidence, reviews, *, video=None, project=None, ffmpeg="ffmpeg"):
    if "excerpts" in evidence:
        clips = evidence["excerpts"]
        require(isinstance(reviews, dict) and set(reviews) == set(clips),
                "Sample verdicts must cover exactly the frozen excerpt IDs")
        for name, clip in clips.items():
            path = project_path(project, plan["sample_excerpts"][name]["video"]) if project is not None else None
            check_reviews(plan, clip, reviews[name], video=path, ffmpeg=ffmpeg)
        visual_reviewers = {review["visual"]["reviewer_id"] for review in reviews.values()}
        other_reviewers = {review[role]["reviewer_id"] for review in reviews.values()
                           for role in ("editorial", "technical") if role in review}
        require(visual_reviewers.isdisjoint(other_reviewers),
                "Keep composition and technical/editorial reviewers distinct across the sample round")
        return
    roles = {"visual", "editorial", "playback"}
    opening_required = includes_opening(plan, evidence.get("excerpt_id"))
    if opening_required:
        roles.add("beginner")
    if ("editor_manifest_digest" in evidence or evidence.get("excerpt_id") or evidence.get("targeted_checks")
            or evidence["geometry_frames"] or evidence["transition_windows"]):
        roles.add("technical")
    require(isinstance(reviews, dict), "Missing required cut review verdicts")
    playback = reviews.get("playback")
    if isinstance(playback, dict) and playback.get("coverage") == "separate_review" and evidence["media"]["has_audio"]:
        roles.add("technical")
    require(set(reviews) == roles, "Missing required cut review verdicts")
    frame_count = evidence["media"]["frame_count"]
    for role, review in reviews.items():
        identity(review, "reviewer_id", role)
        require(review["reviewer_id"] not in (plan["writer_id"], plan["director_id"]),
                f"{role}: review must be independent of the writer and director")
        require(review.get("candidate_digest") == evidence["candidate_digest"], f"{role}: stale cut evidence")
        findings = review.get("findings", [])
        require(isinstance(findings, list), f"{role}: findings must be an array")
        locations = []
        for finding in findings:
            fields(finding, ("criterion",), f"{role} finding")
            frames = review_frames(finding, frame_count, f"{role} finding")
            locations.append(f"{finding['criterion']} at frames {frames}: {finding['observation']}")
        require(review.get("decision") == "APPROVE" and not locations,
                f"{role}: cut review has not approved" + ("; " + "; ".join(locations) if locations else ""))

    if "technical" in roles:
        require(reviews["technical"]["reviewer_id"] != reviews["visual"]["reviewer_id"],
                "Visual QC and technical verdicts must come from distinct reviewers")
        check_targeted_reviews(reviews["technical"], evidence)
    visual = reviews["visual"]
    editorial = reviews["editorial"]
    require(visual["reviewer_id"] != editorial["reviewer_id"],
            "Composition and editorial verdicts must come from distinct reviewers")
    layouts = visual.get("layout_checks")
    require(isinstance(layouts, list) and bool(layouts), "Visual QC must cite inspected layout frames")
    require(visual.get("phone_size_inspected") is True, "Visual QC must inspect the sequence at phone size")
    require(visual.get("phone_review_files", {}) == evidence.get("phone_review_files", {}),
            "Visual QC must identify the exact files used for phone review")
    layout_frames = set()
    for layout in layouts:
        fields(layout, ("subject", "motion", "balance", "caption_area"), "phone layout")
        layout_frames.update(review_frames(layout, frame_count, "composition layout"))
    timing = evidence["timing"]
    scenes = timing["scenes"] if evidence["stage"] in FULL_STAGES else timing.get("excerpt_scenes", [])
    for scene in scenes:
        require(any(scene["start"] <= frame < scene["end"] for frame in layout_frames),
                f"{scene['id']}: cite a layout check within this scene")
    for criterion in ("progression", "pacing"):
        review_frames(editorial.get(criterion), frame_count, f"editorial {criterion}")
    ending = review_frames(editorial.get("ending_or_handoff"), frame_count, "editorial ending_or_handoff")
    require(evidence["editorial_frame"] in ending, "Editorial ending_or_handoff must cite the actual resolution or handoff frame")
    if evidence["stage"] in FULL_STAGES:
        observations = visual.get("scenes")
        require(isinstance(observations, dict) and set(observations) == {scene["id"] for scene in plan["scenes"]},
                "Visual QC must assess the composition and action of every scene")
        composition_by_description = {}
        scene_groups = {}
        for identifier, observation in observations.items():
            fields(observation, ("observed_composition_id", "observed_composition", "observed_action",
                                 "contribution_to_brief"), identifier)
            group = " ".join(observation["observed_composition_id"].casefold().split())
            description = " ".join(observation["observed_composition"].casefold().split())
            require(composition_by_description.setdefault(description, group) == group,
                    f"{identifier}: identical observed composition descriptions have conflicting group IDs")
            scene_groups[identifier] = group
        if plan["format"] == "jeffrit-chalk":
            require(len(set(scene_groups.values())) >= MIN_FULL_COMPOSITIONS,
                    "Visual QC must report at least six distinct observed compositions")
            require(visual.get("distinct_compositions_accepted") is True,
                    "Visual QC must accept the actual composition changes across the full cut")
        ordered_ids = [scene["id"] for scene in evidence["timing"]["scenes"]]
        for _, held in groupby(ordered_ids, key=scene_groups.__getitem__):
            span = list(held)
            if sum(evidence["scene_seconds"][identifier] for identifier in span) > 20.001:
                text(observations[span[0]].get("long_hold_rationale"),
                     f"{span[0]} through {span[-1]}: justify the continuous hold over about 20 seconds")
        for scene in evidence["timing"]["scenes"]:
            observed = observations[scene["id"]]
            action = ordered_frames(observed.get("action_frames"), 2, frame_count, f"{scene['id']} action")
            require(action == scene["action"], f"{scene['id']}: cite its visible before/after action")
    if opening_required and plan["format"] == "jeffrit-chalk":
        phases = visual.get("laptop_intro")
        match_check_ids(phases, dict.fromkeys(LAPTOP_PHASES), "observed physical laptop intro")
        for phase, frame in zip(LAPTOP_PHASES, evidence["timing"]["laptop_intro"]):
            require(review_frames(phases[phase], frame_count, f"laptop {phase}") == [frame],
                    f"laptop {phase}: cite the actual phase frame")
        require(visual.get("hands_free_physical_laptop") is True, "Visual QC must accept the hands-free laptop action")

    if "editor_manifest_digest" in evidence:
        preview = evidence["timing"]["editor_preview"]
        observed_preview = reviews["technical"].get("editor_preview")
        fields(observed_preview, ("inputs_checked",), "technical editor preview")
        for name in ("timeline", "composition", "fps", "frame_count"):
            require(observed_preview.get(name) == preview[name],
                    f"technical editor preview: observed {name} must match the frozen timeline")
        if "has_audio" in preview:
            require(observed_preview.get("has_audio") is preview["has_audio"],
                    "Technical must confirm whether the editor actually delivers audio")
        active = observed_preview.get("active_inputs")
        require(isinstance(active, list) and all(isinstance(name, str) for name in active)
                and sorted(active) == sorted(preview["active_inputs"]),
                "Technical must confirm every active playback input from the live editor")
        if "native_revision" in evidence:
            require(observed_preview.get("native_revision") == evidence["native_revision"],
                    "Technical must confirm the live project-native revision")
        # The editor route has no decoded frame hashes. The reviewer must step the
        # actual playhead and describe the change across every required action.
        observed = visual.get("editor_actions")
        require(isinstance(observed, list), "Visual QC must record frame-stepped editor actions")
        for action in observed:
            fields(action, ("observation",), "frame-stepped editor action")
        require([action.get("frames") for action in observed] == evidence["editor_actions"],
                "Editor action observations must cover the exact opening and scene action frames in order")

    check_playback(plan, evidence, reviews)
    if "beginner" in roles:
        check_observed_opening(plan, evidence, reviews["beginner"], video, ffmpeg)
