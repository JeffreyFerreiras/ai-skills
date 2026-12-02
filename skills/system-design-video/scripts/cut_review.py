"""Validate the plan and bind cut-review evidence to decoded frames and actual media."""

from __future__ import annotations

import hashlib
import json
import subprocess
from fractions import Fraction
from pathlib import Path

from scene_bridge import artifact, file_hash, integer, probe_video, project_path, require, text


LAPTOP_PHASES = ("closed", "moving", "open", "teaching_handoff")
OPENING_FIELDS = ("definition", "objective", "walkthrough")
COMPREHENSION_FIELDS = ("actor", "choice", "consequence")
FULL_STAGES = ("rough", "encoded")
MIN_CHALK_COMPOSITIONS = 6


def fields(record, names, label):
    require(isinstance(record, dict), f"{label}: expected an object")
    for name in names:
        text(record.get(name), f"{label}.{name}")


def needs_narration_comprehension(plan):
    return plan["format"] != "visual-study" and plan["audio"] == "narrated" and plan["scope"] == "full"


def cut_path(project, name):
    text(name, "project-relative cut file")
    return project_path(project, name.replace("\\", "/")).resolve()


def logical_input_name(name):
    text(name, "project-relative editor input")
    path = Path(name.replace("\\", "/"))
    require(path.parts and not path.anchor and ".." not in path.parts
            and all(part.casefold() != ".git" for part in path.parts), f"Expected project-relative input: {name}")
    return path.as_posix()


def check_plan(plan, project, *, native_document=None):
    require(isinstance(plan, dict) and type(plan.get("schema_version")) is int
            and plan["schema_version"] == 1, "Expected cut plan schema_version 1")
    fields(plan, ("writer_id", "director_id"), "plan")
    require(plan["writer_id"] != plan["director_id"], "The scene director must be a non-author")
    require(plan.get("format") in ("lesson", "jeffrit-chalk", "visual-study"), "Select the brief's format")
    require(plan.get("scope") in ("full", "sample"), "Select full or sample scope")
    require(plan.get("audio") in ("narrated", "sound", "silent"), "Select the brief's audio mode")
    if "sound_effects_required" in plan:
        require(type(plan["sound_effects_required"]) is bool, "sound_effects_required must be a boolean")
        require(plan["audio"] != "silent" or not plan["sound_effects_required"],
                "A silent brief cannot require sound effects")
    reference = plan.get("production_document")
    fields(reference, ("path",), "production document")
    if native_document is None:
        document = artifact(project, {**reference, "path": reference["path"].replace("\\", "/")})
    else:
        require(hashlib.sha256(native_document).hexdigest() == reference.get("sha256"),
                "Stale native production document")
    scenes = plan.get("scenes")
    require(isinstance(scenes, list) and bool(scenes), "Plan the visible shots and actions")
    identifiers = set()
    previous = None
    for scene in scenes:
        fields(scene, ("id", "composition", "purpose", "action"), "scene")
        require(scene["id"] not in identifiers, f"Duplicate scene {scene['id']}")
        identifiers.add(scene["id"])
        composition = scene["composition"].strip().casefold()
        require(composition != previous, "Combine adjacent beats that hold the same composition")
        previous = composition
    if plan["scope"] == "full" and plan["format"] == "jeffrit-chalk":
        compositions = {scene["composition"].strip().casefold() for scene in scenes}
        require(len(compositions) >= MIN_CHALK_COMPOSITIONS,
                "A full Jeffrit chalk cut needs at least six materially distinct compositions")
    targeted = plan.get("targeted_checks", {})
    require(isinstance(targeted, dict), "Plan targeted_checks must be an object keyed by check ID")
    split = plan.get("sample_excerpts")
    if "sample_excerpts" in plan:
        require(isinstance(split, dict) and set(split) == {"opening", "secondary"},
                "Declare the first and secondary sample files")
        fields(split, ("opening", "secondary"), "sample excerpt file paths")
        require(split["opening"] != split["secondary"], "Declare two distinct sample files")
    for identifier, check in targeted.items():
        text(identifier, "targeted check ID")
        fields(check, ("expected",), identifier)
        require(check.get("kind") in ("geometry", "transition"), f"{identifier}: use geometry or transition")
        if plan["scope"] == "full" or "include_in_sample" in check:
            require(type(check.get("include_in_sample")) is bool, f"{identifier}: set include_in_sample to true or false")
        if "sample_excerpt" in check:
            require(split and check["sample_excerpt"] in split and
                    (plan["scope"] == "sample" or check["include_in_sample"]),
                    f"{identifier}: assign a sample check to a declared excerpt")
    phone_files = plan.get("phone_review_files", {})
    require(isinstance(phone_files, dict), "phone_review_files must be keyed by stage or secondary excerpt")
    locations = {"sample"}
    if plan["scope"] == "full":
        locations.update(FULL_STAGES)
    if split:
        locations.add("secondary")
    require(phone_files.keys() <= locations, "Declare phone review files for an applicable stage or excerpt")
    for paths in phone_files.values():
        require(isinstance(paths, list), "List the separate files used for phone review")
        for path in paths:
            if native_document is None:
                cut_path(project, path)
            else:
                logical_input_name(path)
    if plan["format"] != "visual-study":
        opening = plan.get("opening")
        fields(opening, ("mechanism", "action"), "opening")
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
    if needs_narration_comprehension(plan):
        fields(plan.get("comprehension_questions"), COMPREHENSION_FIELDS, "narration comprehension questions")
    if plan["format"] == "jeffrit-chalk":
        fields(plan.get("laptop_intro"), LAPTOP_PHASES, "physical laptop intro plan")
    return plan


def ordered_frames(values, length, limit, label):
    require(isinstance(values, list) and len(values) == length, f"{label}: expected {length} frame indexes")
    for value in values:
        integer(value, f"{label} frame")
    require(values == sorted(set(values)) and values[-1] < limit,
            f"{label}: use strictly increasing frame indexes in the playable candidate")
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


def check_targeted_timing(plan, timing, stage, frame_count, excerpt):
    planned = {
        identifier: check for identifier, check in plan.get("targeted_checks", {}).items()
        if stage in FULL_STAGES or ((plan["scope"] == "sample" or check["include_in_sample"])
                                    and check.get("sample_excerpt", "opening") == excerpt)
    }
    timing_by_id = timing.get("targeted_checks", {})
    match_check_ids(timing_by_id, planned, "timing targeted_checks")
    bound = {}
    for identifier, check in planned.items():
        if check["kind"] == "geometry":
            frames = ordered_frames(timing_by_id[identifier], 1, frame_count, identifier)
        else:
            frames = list(transition_window(timing_by_id[identifier], frame_count, identifier))
        bound[identifier] = {"kind": check["kind"], "expected": check["expected"], "frames": frames}
    return bound


def check_timing(plan, timing, stage, frame_count, excerpt="opening"):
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
    targeted = check_targeted_timing(plan, timing, stage, frame_count, excerpt)
    targeted_windows = {tuple(check["frames"]) for check in targeted.values() if check["kind"] == "transition"}
    if plan["format"] != "visual-study" and excerpt == "opening":
        opening = timing.get("opening")
        require(isinstance(opening, dict), "Playable opening timing is required")
        walkthrough = integer(opening.get("walkthrough"), "walkthrough frame")
        require(walkthrough < frame_count, "Walkthrough onset must be in the playable candidate")
        joins.add(walkthrough)
        for key in ("definition", "objective"):
            # These are inclusive evidence ranges, so their last frame precedes the walkthrough.
            frames.update(ordered_frames(opening.get(key), 2, walkthrough, f"opening {key}"))
        first_action = ordered_frames(opening.get("first_action"), 2, frame_count, "opening meaningful action")
        require(first_action[-1] <= walkthrough, "Opening action must show its result by the walkthrough handoff")
        actions.append(first_action)
    if plan["format"] == "jeffrit-chalk" and excerpt == "opening":
        laptop = ordered_frames(timing.get("laptop_intro"), 4, frame_count, "physical laptop intro and handoff")
        require(laptop[-1] <= walkthrough, "Laptop opening must hand off by the walkthrough onset")
        actions.append(laptop[:3])
        joins.add(laptop[-1])

    if stage in FULL_STAGES:
        scenes = timing.get("scenes")
        require(isinstance(scenes, list) and len(scenes) == len(plan["scenes"]),
                "Playable timing must cover every planned scene")
        next_start = 0
        for scene, shot in zip(scenes, plan["scenes"]):
            require(isinstance(scene, dict) and scene.get("id") == shot["id"],
                    "Playable scene IDs and order must match the frozen plan")
            start, end = scene.get("start"), scene.get("end")
            identifier = shot["id"]
            integer(start, f"{identifier}.start")
            integer(end, f"{identifier}.end", start + 2)
            require(start == next_start and end <= frame_count, f"{identifier}: gap, overlap or out-of-cut window")
            next_start = end
            action = ordered_frames(scene.get("action"), 2, frame_count, f"{identifier}.action")
            inside_scene = start <= action[0] and action[-1] < end
            held_arrival = action == [start - 1, start]
            held_opening = start == 0 and action == [end - 1, end]
            require(inside_scene or held_arrival or held_opening,
                    f"{identifier}: cite an in-scene change or the exact cut for a held shot")
            actions.append(action)
            frames.update((start, end - 1))
            if start:
                joins.add(start)
        require(next_start == frame_count, "Playable scene windows must cover through the last frame")
    for join in joins:
        require(0 < join < frame_count - 1, "Join evidence needs a frame on each side")
        # A longer explicit transition window can provide all the join evidence.
        if not any(start < join < end for start, end in transitions | targeted_windows):
            transitions.add((join - 1, join + 1))
    for start, end in transitions | targeted_windows:
        frames.update(range(start, end + 1))
    frames.update(geometry)
    frames.update(check["frames"][0] for check in targeted.values() if check["kind"] == "geometry")
    for action in actions:
        frames.update(action)
    return sorted(frames), actions, geometry, [list(window) for window in sorted(transitions)], targeted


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
    result = subprocess.run(command, capture_output=True, text=True, timeout=120, check=True)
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


def bind_evidence(plan, evidence):
    bound = json.dumps({"plan": plan, "evidence": evidence}, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return {**evidence, "candidate_digest": hashlib.sha256(bound.encode()).hexdigest()}


def cut_intervals(plan, timing, stage, metadata, excerpt="opening"):
    indexes, actions, geometry, transitions, targeted = check_timing(
        plan, timing, stage, metadata["frame_count"], excerpt)
    intervals = {"stage": stage, "media": metadata, "timing": timing,
                 "geometry_frames": geometry, "transition_windows": transitions,
                 "targeted_checks": targeted}
    if stage == "sample":
        intervals["excerpt"] = excerpt
    return intervals, indexes, actions


def long_holds(intervals, seconds_at):
    if intervals["stage"] not in FULL_STAGES:
        return []
    frame_duration = 1 / intervals["media"]["fps"]
    return [s["id"] for s in intervals["timing"]["scenes"]
            if seconds_at(s["end"] - 1) - seconds_at(s["start"]) + frame_duration > 20.001]


def phone_artifacts(plan, project, stage, excerpt="opening"):
    location = "secondary" if excerpt == "secondary" else stage
    paths = [cut_path(project, name) for name in plan.get("phone_review_files", {}).get(location, [])]
    return {path.relative_to(project).as_posix(): file_hash(path) for path in paths}


def build_evidence(plan, timing, video, stage, ffmpeg, ffprobe, project, excerpt="opening"):
    require(stage in ("sample", *FULL_STAGES), "Unknown cut review stage")
    require(stage == "sample" or plan["scope"] == "full", "Full cut review requires a full plan")
    video_sha256 = file_hash(video)
    metadata = probe_video(video, ffprobe)
    audio = subprocess.run([ffprobe, "-v", "error", "-select_streams", "a", "-show_entries",
                            "stream=index", "-of", "json", str(video)],
                           capture_output=True, timeout=60, check=True)
    metadata["audio_streams"] = [stream["index"] for stream in json.loads(audio.stdout)["streams"]]
    metadata["has_audio"] = bool(metadata["audio_streams"])
    if plan["audio"] != "silent":
        require(metadata["audio_streams"], "The cut has no audio stream for required listening")
    intervals, indexes, actions = cut_intervals(plan, timing, stage, metadata, excerpt)
    samples = decoded_samples(video, indexes, ffmpeg)
    require(all(len({samples[index]["sha256"] for index in action}) == len(action) for action in actions),
            "An action's encoded evidence repeats identical frames; cite its visible change")
    require(file_hash(video) == video_sha256, "Video changed during evidence capture")
    return bind_evidence(plan, {**intervals, "video_sha256": video_sha256, "samples": samples,
                                "phone_review_files": phone_artifacts(plan, project, stage, excerpt),
                                "holds_over_20_seconds": long_holds(intervals, lambda i: samples[i]["seconds"])})


def build_editor_evidence(plan, timing, manifest, required_documents, *, native_files=None):
    """The caller verifies the live snapshot. Frame seconds here are editor coordinates, not decoded PTS."""
    require(plan["scope"] == "full", "Rough editor review requires a full plan")
    editor = manifest["plan"].get("rough_editor")
    fields(editor, ("timeline", "sequence"), "rough_editor")
    fps = editor.get("fps")
    require(type(fps) in (float, int) and 0 < fps < float("inf"), "Declare the playable timeline FPS")
    count = integer(editor.get("frame_count"), "rough_editor.frame_count", 1)
    project = Path(manifest["project"]).resolve()
    if native_files is None:
        files = {project / e["path"] for e in manifest["entries"] if e["kind"] == "file"}
        overlays = phone_artifacts(plan, project, "rough")
    else:
        files = set(native_files)
        overlays = {}
        for path in plan.get("phone_review_files", {}).get("rough", []):
            name = logical_input_name(path)
            require(name in files, f"{name}: missing from native editor receipt")
            overlays[name] = native_files[name]["sha256"]
    required = {editor["timeline"], *required_documents, *overlays}
    for key in ("source_files", "audio_files", "other_inputs"):
        paths = editor.get(key)
        require(isinstance(paths, list) and all(isinstance(p, str) and p for p in paths),
                f"Declare the active editor {key}")
        if key == "source_files" or (key == "audio_files" and plan["audio"] != "silent"):
            require(paths, f"List the active editor {key}, including embedded inputs by their containing file")
        required.update(paths)
    if native_files is None:
        missing = [name for name in sorted(required) if cut_path(project, name) not in files]
        require(not missing, f"Active editor files missing from snapshot: {missing}")
    else:
        names = {logical_input_name(name) for name in required}
        require(names == files, "Native editor receipt must cover exactly the active inputs and cut documents")
    metadata = {"fps": fps, "frame_count": count, "has_audio": bool(editor["audio_files"])}
    intervals, indexes, _ = cut_intervals(plan, timing, "rough", metadata)
    return bind_evidence(plan, {**intervals, "editor_snapshot_digest": manifest["digest"], "phone_review_files": overlays,
                                "editor_timeline": logical_input_name(editor["timeline"]),
                                "editor_sequence": editor["sequence"],
                                "editor_frame_seconds": {i: i / fps for i in indexes},
                                "holds_over_20_seconds": long_holds(intervals, lambda i: i / fps)})


def review_frames(observation, frame_count, label):
    fields(observation, ("observation",), label)
    frames = observation.get("frames")
    require(isinstance(frames, list) and 1 <= len(frames) <= 2,
            f"{label}: cite one frame or an inclusive frame range")
    return ordered_frames(frames, len(frames), frame_count, label)


def check_observed_opening(plan, evidence, review):
    frame_count = evidence["media"]["frame_count"]
    opening = evidence["timing"]["opening"]
    require(review.get("answered_before_brief") is True, "Record the beginner's first response before the brief")
    source = "editor" if "editor_snapshot_digest" in evidence else "rendered"
    modality = f"heard_{source}_speech" if plan["audio"] == "narrated" else f"read_{source}_picture"
    require(review.get("opening_source") == modality, "Required opening listening or visible-text review is pending")
    fields(review.get("definition"), ("plain_language",), "beginner definition")
    handoff = opening["walkthrough"]
    for key, window in (("definition", opening["definition"]), ("objective", opening["objective"]),
                        ("first_action", opening["first_action"]), ("walkthrough_handoff", [handoff - 1, handoff + 1])):
        frames = review_frames(review.get(key), frame_count, f"beginner {key}")
        if key == "first_action":
            require(len(frames) == 2, "beginner first_action: cite distinct before and after frames")
        require(window[0] <= frames[0] <= frames[-1] <= window[-1],
                f"beginner {key}: cite its actual opening frames")


def check_playback(plan, evidence, playback):
    frame_count = evidence["media"]["frame_count"]
    has_audio = evidence["media"]["has_audio"]
    coverage = "continuous_1x_picture_and_sound" if has_audio else "continuous_1x_picture"
    require(playback.get("coverage") == coverage, "Required normal-speed playback or listening is pending")
    played = [0, frame_count - 1] if frame_count > 1 else [0]
    frames = ordered_frames(playback.get("played_frames"), len(played), frame_count, "played_frames")
    require(frames == played, "Required playback must run continuously from the first through the last frame")
    review_frames(playback.get("playback_observation"), frame_count, "continuous playback observation")
    if plan["audio"] == "sound":
        heard = playback.get("audible_content")
        review_frames(heard, frame_count, "audible content")
        require(heard.get("heard_expected_sound") is True, "Playback Reviewer must hear the sound called for by the brief")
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
            require(review_frames(silence, frame_count, "sound-enabled silence check") == played
                    and silence.get("confirmed_silent") is True,
                    "Confirm silence over the complete sound-enabled playback")
    if "editor_snapshot_digest" in evidence:
        editor = playback.get("editor_playback")
        fields(editor, ("timeline",), "editor playback")
        require(Path(editor["timeline"].replace("\\", "/")) == Path(evidence["editor_timeline"])
                and editor.get("sequence") == evidence["editor_sequence"]
                and editor.get("fps") == evidence["media"]["fps"] and editor.get("frame_count") == frame_count,
                "Confirm the actual editor timeline, sequence, FPS and frame count during playback")
        observations = editor.get("observations")
        require(isinstance(observations, list) and len(observations) >= 2,
                "Record in-order observations from editor playback")
        intervals = [review_frames(o, frame_count, "editor playback") for o in observations]
        require(intervals[0][0] == 0 and intervals[-1][-1] == frame_count - 1
                and all(a[-1] < b[0] for a, b in zip(intervals, intervals[1:])),
                "Editor observations must be in playback order from opening through ending")
    if evidence["stage"] not in FULL_STAGES or plan["audio"] == "silent":
        return
    if needs_narration_comprehension(plan):
        require(playback.get("answered_before_brief") is True, "Record the listener's first response before the brief")
        review_frames(playback.get("narration_continuity"), frame_count, "assembled narration continuity")
        questions = {key: plan["comprehension_questions"][key] for key in COMPREHENSION_FIELDS}
        answers = playback.get("comprehension_answers")
        match_check_ids(answers, questions, "narration comprehension answers")
        for key, question in questions.items():
            answer = answers[key]
            review_frames(answer, frame_count, f"narration comprehension {key}")
            require(answer.get("question") == question, f"narration comprehension {key}: answer the frozen question")
    if plan["format"] != "jeffrit-chalk" and not plan.get("sound_effects_required"):
        return
    require(playback.get("sound_effects_accepted") is True, "Playback Reviewer must accept the sound-effects pass")
    cues = playback.get("sound_effects")
    require(isinstance(cues, list) and bool(cues), "Document a listening pass for the sound effects")
    for cue in cues:
        fields(cue, ("observation",), "sound effect")
        ordered_frames(cue.get("frames"), 2, frame_count, "sound-effect interval")


def check_targeted_reviews(review, evidence):
    frame_count = evidence["media"]["frame_count"]
    planned = evidence.get("targeted_checks", {})
    observations_by_id = review.get("targeted_checks", {})
    match_check_ids(observations_by_id, planned, "technical review targeted_checks")
    for identifier, observation in observations_by_id.items():
        frames = review_frames(observation, frame_count, identifier)
        require(frames == planned[identifier]["frames"], f"{identifier}: reviewer frames must match the playable timing")
    for key, expected in (("geometry_checks", [[frame] for frame in evidence["geometry_frames"]]),
                          ("transition_checks", evidence["transition_windows"])):
        observations = review.get(key)
        require(isinstance(observations, list), f"technical: {key} must be an array")
        actual = [review_frames(observation, frame_count, key) for observation in observations]
        require(sorted(actual) == expected, f"technical: {key} must cover every required frame or window")


def check_reviews(plan, evidence, reviews, *, video=None, ffmpeg="ffmpeg"):
    roles = {"visual", "editorial", "playback"}
    opening_excerpt = evidence.get("excerpt") != "secondary"
    if plan["format"] != "visual-study" and opening_excerpt:
        roles.add("beginner")
    if evidence.get("targeted_checks") or evidence["geometry_frames"] or evidence["transition_windows"]:
        roles.add("technical")
    require(isinstance(reviews, dict) and set(reviews) == roles, "Missing required cut review verdicts")
    frame_count = evidence["media"]["frame_count"]
    for role, review in reviews.items():
        fields(review, ("reviewer_id",), role)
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
    require(visual.get("phone_size_inspected") is True, "Visual QC must inspect playback at phone size")
    require(visual.get("phone_review_files", {}) == evidence["phone_review_files"],
            "Visual QC must identify the separate files used for phone review")
    layouts = visual.get("layout_checks")
    require(isinstance(layouts, list) and bool(layouts), "Visual QC must cite inspected layout frames")
    layout_frames = set()
    for layout in layouts:
        fields(layout, ("subject", "caption_area"), "phone layout")
        layout_frames.update(review_frames(layout, frame_count, "composition layout"))
    for criterion in ("progression", "pacing", "ending_or_handoff"):
        review_frames(editorial.get(criterion), frame_count, f"editorial {criterion}")
    if evidence["stage"] in FULL_STAGES:
        observations = visual.get("scenes")
        require(isinstance(observations, dict) and set(observations) == {scene["id"] for scene in plan["scenes"]},
                "Visual QC must assess the composition and action of every scene")
        observed_compositions = set()
        for scene in evidence["timing"]["scenes"]:
            identifier = scene["id"]
            observation = observations[identifier]
            fields(observation, ("observed_composition_id", "observed_composition", "observed_action",
                                 "teaching_contribution"), identifier)
            action = ordered_frames(observation.get("action_frames"), 2, frame_count, f"{identifier} action")
            require(action == scene["action"], f"{identifier}: cite the visible before/after action in this scene")
            observed_compositions.add(observation["observed_composition_id"].strip().casefold())
            if identifier in evidence["holds_over_20_seconds"]:
                text(observation.get("long_hold_rationale"), f"{identifier}: justify the hold over about 20 seconds")
            require(any(scene["start"] <= frame < scene["end"] for frame in layout_frames),
                    f"{identifier}: cite a layout check within this scene")
        if plan["format"] == "jeffrit-chalk":
            require(len(observed_compositions) >= MIN_CHALK_COMPOSITIONS,
                    "Visual QC must report at least six distinct observed compositions")
            require(visual.get("distinct_compositions_accepted") is True,
                    "Visual QC must accept the actual composition changes across the Jeffrit chalk cut")
    if plan["format"] == "jeffrit-chalk" and opening_excerpt:
        phases = visual.get("laptop_intro")
        match_check_ids(phases, dict.fromkeys(LAPTOP_PHASES), "observed physical laptop intro")
        for phase, frame in zip(LAPTOP_PHASES, evidence["timing"]["laptop_intro"]):
            observed = phases[phase]
            require(review_frames(observed, frame_count, f"laptop {phase}") == [frame],
                    f"laptop {phase}: cite the actual phase frame")
        require(visual.get("hands_free_physical_laptop") is True, "Visual QC must accept the hands-free laptop action")

    if "beginner" in roles:
        check_observed_opening(plan, evidence, reviews["beginner"])
    check_playback(plan, evidence, reviews["playback"])
    if "beginner" in roles and "video_sha256" in evidence:
        frames = reviews["beginner"]["first_action"]["frames"]
        samples = {int(index): sample for index, sample in evidence["samples"].items()}
        missing = [index for index in frames if index not in samples]
        if missing:
            require(video is not None and file_hash(video) == evidence["video_sha256"],
                    "Supply the exact rendered candidate for the reviewer's opening frames")
            samples.update(decoded_samples(video, missing, ffmpeg))
            require(file_hash(video) == evidence["video_sha256"], "Video changed during opening review")
        require(samples[frames[0]]["sha256"] != samples[frames[1]]["sha256"],
                "The reviewer's opening action frames show identical pictures")
