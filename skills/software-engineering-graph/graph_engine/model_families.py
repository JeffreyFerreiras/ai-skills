"""Resolve native model families from the Codex host catalog. Keep standalone copies identical."""

import json
import os
from pathlib import Path
import re


MODEL = re.compile(r"gpt-([0-9]+(?:\.[0-9]+)*)-(astra|sol)")
EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")


def native_catalog():
    """Read cached visible Sol and Astra options. None means no cache, {} means no eligible models."""
    path = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "models_cache.json"
    try:
        data = json.loads(path.read_bytes())
    except FileNotFoundError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        raise ValueError("Invalid Codex model catalog. Refresh the Codex model catalog.")
    options = {}
    for row in data["models"]:
        if not isinstance(row, dict) or not isinstance(row.get("slug"), str):
            continue
        model = row.get("slug", "")
        if row.get("visibility") != "list" or not MODEL.fullmatch(model):
            continue
        supported = row.get("supported_reasoning_levels")
        if not isinstance(supported, list):
            continue
        levels = {item["effort"] for item in supported
                  if isinstance(item, dict) and isinstance(item.get("effort"), str)}
        options[model] = tuple(level for level in EFFORTS if level in levels)
    return options


def latest(options, family, effort):
    candidates = {}
    for name, efforts in (options or {}).items():
        match = MODEL.fullmatch(name)
        if match and match[2] == family and effort in efforts:
            candidates[name] = tuple(map(int, match[1].split(".")))
    if not candidates:
        raise ValueError(f"No visible {family} model supports {effort}. Refresh the Codex model catalog.")
    return max(candidates, key=lambda name: (candidates[name], name))
