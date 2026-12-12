"""Host expansions for intelligence-class assignments.

The size matrix assigns each role an intelligence class and requested effort.
This table maps that pair onto a concrete vendor model for the selected host.

New runs default to the Codex catalog with Sol and external Muse assignments.
The explicit Astra catalog and historical catalog defaults remain available.
"""

from typing import Dict, Optional, Tuple

from .model_families import MODEL, latest, native_catalog


INTELLIGENCE_CLASSES = ("economy", "reasoning", "primary-thread")
DEFAULT_HOST = "codex"
LEGACY_HOST = "codex"
MUSE_MODEL = "opencode-go/muse-spark-1.3-contributor"
MUSE_EFFORTS = ("minimal", "low", "medium", "high", "xhigh")
CURRENT_CATALOG_REVISIONS = {"claude": 4, "codex": 13, "codex-astra": 13, "cursor": 5}
SUPPORTED_CATALOG_REVISIONS = {"claude": (1, 3, 4), "codex": (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13), "codex-astra": (2, 3, 4, 5, 6, 7, 8, 9, 10, 13), "cursor": (2, 3, 4, 5)}
MUSE_DEFAULT_NODES = frozenset({
    "impact_mapper", "design_research_architecture", "design_research_validation",
    "code_reviewer_naming", "test_engineer",
})
REASONING_DISPATCH_WEIGHTS = {"high": 3, "xhigh": 4, "max": 5}
MODEL_DISPATCH_WEIGHTS = {
    ("claude-opus-5-5", "high"): 3,
    ("claude-opus-5-5", "xhigh"): 4,
    ("claude-opus-5-5", "max"): 5,
    ("gpt-6.1-sol", "high"): 3,
    ("gpt-6.1-sol", "xhigh"): 4,
    ("gpt-6.1-sol", "max"): 5,
    ("gpt-6-astra", "medium"): 3,
    ("gpt-6-luna", "max"): 3,
    ("gpt-6-sol", "high"): 3,
    ("gpt-6-sol", "xhigh"): 4,
    ("gpt-6-sol", "max"): 5,
}

# (intelligence_class, requested_effort) -> (model, reasoning_effort, dispatch_model)
HOST_MATRIX: Dict[str, Dict[Tuple[str, str], Tuple[str, str, str]]] = {
    "claude": {
        # Haiku 4.5 does not expose effort. Use Sonnet at low effort for
        # economical branches so every approved assignment remains exact.
        ("economy", "max"): ("claude-sonnet-5", "low", "claude-sonnet-5"),
        ("reasoning", "medium"): ("claude-opus-5", "medium", "claude-opus-5"),
        ("reasoning", "high"): ("claude-opus-5", "high", "claude-opus-5"),
        ("reasoning", "xhigh"): ("claude-opus-5", "xhigh", "claude-opus-5"),
        ("reasoning", "max"): ("claude-opus-5", "max", "claude-opus-5"),
        ("primary-thread", "inherited"): ("primary-thread", "inherited", "primary-thread"),
    },
    "codex": {
        ("economy", "max"): ("gpt-5.6-luna", "max", "gpt-5.6-luna"),
        ("reasoning", "medium"): ("gpt-5.6-sol", "medium", "gpt-5.6-sol"),
        ("reasoning", "high"): ("gpt-5.6-sol", "high", "gpt-5.6-sol"),
        ("reasoning", "xhigh"): ("gpt-5.6-sol", "xhigh", "gpt-5.6-sol"),
        ("reasoning", "max"): ("gpt-5.6-sol", "max", "gpt-5.6-sol"),
        ("primary-thread", "inherited"): ("primary-thread", "inherited", "primary-thread"),
    },
    "codex-astra": {
        ("economy", "max"): ("gpt-5.6-luna", "max", "gpt-5.6-luna"),
        ("reasoning", "low"): ("gpt-6-astra", "low", "gpt-6-astra"),
        ("reasoning", "medium"): ("gpt-6-astra", "medium", "gpt-6-astra"),
        ("reasoning", "high"): ("gpt-6-astra", "high", "gpt-6-astra"),
        ("reasoning", "xhigh"): ("gpt-6-astra", "xhigh", "gpt-6-astra"),
        ("reasoning", "max"): ("gpt-6-astra", "max", "gpt-6-astra"),
        ("primary-thread", "inherited"): ("primary-thread", "inherited", "primary-thread"),
    },
    "cursor": {
        ("economy", "max"): ("composer-2.5", "high", "composer-2.5"),
        ("reasoning", "medium"): ("cursor-grok-4.6", "medium", "cursor-grok-4.6-medium"),
        ("reasoning", "high"): ("cursor-grok-4.6", "high", "cursor-grok-4.6-high"),
        ("reasoning", "xhigh"): ("cursor-grok-4.6", "xhigh", "cursor-grok-4.6-xhigh"),
        ("reasoning", "max"): ("cursor-grok-4.6", "xhigh", "cursor-grok-4.6-xhigh"),
        ("primary-thread", "inherited"): ("primary-thread", "inherited", "primary-thread"),
    },
}

SUPERVISOR_CLASS = {
    "claude": ("reasoning", "xhigh"),
    "codex": ("reasoning", "xhigh"),
    "codex-astra": ("reasoning", "xhigh"),
    "cursor": ("reasoning", "high"),
}
PUBLICATION_CLASS = {
    "claude": ("economy", "max"),
    "codex": ("economy", "max"),
    "codex-astra": ("economy", "max"),
    "cursor": ("economy", "max"),
}

def is_retired_model(model: str) -> bool:
    return model.startswith("gpt-5.6-")


def require_active_model(model: str) -> None:
    """Historical catalog knowledge never authorizes a new retired-model launch."""
    if is_retired_model(model):
        raise ValueError("MODEL_RETIRED")


# Defaults and selectable pairs are separate. HOST_MATRIX stays frozen for old approvals.
# These pairs are catalog knowledge, not evidence of account/runtime availability.
MODEL_OPTIONS_V3 = {
    "codex": {
        "gpt-5.6-luna": ("low", "medium", "high", "xhigh", "max"),
        "gpt-5.6-sol": ("low", "medium", "high", "xhigh", "max"),
        "gpt-5.6-terra": ("low", "medium", "high", "xhigh", "max"),
        "gpt-6-astra": ("low", "medium", "high", "xhigh", "max"),
    },
    "claude": {
        "claude-sonnet-5": ("low", "medium", "high", "xhigh", "max"),
        "claude-opus-5": ("low", "medium", "high", "xhigh", "max"),
        "claude-fable-5-1": ("low", "medium", "high", "xhigh", "max"),
    },
    "cursor": {
        "gemini-3.8-flash": ("low", "medium", "high"),
        "grok-4.7": ("low", "medium", "high", "xhigh"),
        "composer-2.5": ("high",),
        "claude-sonnet-5": ("low", "medium", "high", "xhigh", "max"),
        "claude-opus-5": ("low", "medium", "high", "xhigh", "max"),
        "claude-fable-5-1": ("low", "medium", "high", "xhigh", "max"),
        "gpt-5.6-sol": ("low", "medium", "high", "xhigh", "max"),
    },
}
MODEL_OPTIONS_V3["codex-astra"] = MODEL_OPTIONS_V3["codex"]
MODEL_OPTIONS_V6 = dict(MODEL_OPTIONS_V3)
MODEL_OPTIONS_V6["codex"] = {
    **MODEL_OPTIONS_V3["codex"],
    "gpt-6-luna": ("low", "medium", "high", "xhigh", "max"),
    "gpt-6-sol": ("low", "medium", "high", "xhigh", "max"),
}
MODEL_OPTIONS_V6["codex-astra"] = MODEL_OPTIONS_V6["codex"]
MODEL_OPTIONS_V7 = dict(MODEL_OPTIONS_V6)
MODEL_OPTIONS_V7["codex"] = {
    **MODEL_OPTIONS_V6["codex"],
    "gpt-6.1-sol": ("low", "medium", "high", "xhigh", "max"),
}
MODEL_OPTIONS_V7["codex-astra"] = MODEL_OPTIONS_V7["codex"]
# The public knowledge inventory is also used by historical token accounting.
# New selections use model_options(), never this additive audit inventory.
CLAUDE_55_OPTIONS = {
    "claude-sonnet-5-5": ("low", "medium", "high", "xhigh", "max"),
    "claude-opus-5-5": ("low", "medium", "high", "xhigh", "max"),
}
MODEL_OPTIONS = dict(MODEL_OPTIONS_V7)
for _host in ("claude", "cursor"):
    MODEL_OPTIONS[_host] = {**MODEL_OPTIONS_V7[_host], **CLAUDE_55_OPTIONS}
CURRENT_MODEL_OPTIONS = {
    host: {model: efforts for model, efforts in options.items()
           if not is_retired_model(model)}
    for host, options in MODEL_OPTIONS_V7.items()
}
MODEL_OPTIONS_V9 = dict(CURRENT_MODEL_OPTIONS)
for _host in ("codex", "codex-astra"):
    MODEL_OPTIONS_V9[_host] = {**CURRENT_MODEL_OPTIONS[_host], MUSE_MODEL: MUSE_EFFORTS}
MODEL_OPTIONS_V10 = dict(MODEL_OPTIONS_V9)
for _host in ("codex", "codex-astra"):
    MODEL_OPTIONS_V10[_host] = {
        **MODEL_OPTIONS_V9[_host],
        "gpt-6.1-terra": ("low", "medium", "high", "xhigh", "max", "ultra"),
    }
    MODEL_OPTIONS[_host] = {
        **MODEL_OPTIONS[_host], "gpt-6.1-terra": MODEL_OPTIONS_V10[_host]["gpt-6.1-terra"],
    }
CODEX_62_OPTIONS = {
    model: ("low", "medium", "high", "xhigh", "max", "ultra")
    for model in ("gpt-6.2-sol", "gpt-6.2-astra")
}
# Offline graph previews retain a finite catalog. Actual dispatch still needs host preflight.
GRAPH_EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra")
OFFLINE_NATIVE = {**CODEX_62_OPTIONS, "gpt-6.3-astra": GRAPH_EFFORTS}
for _host in ("codex", "codex-astra"):
    MODEL_OPTIONS[_host] = {**MODEL_OPTIONS[_host], **OFFLINE_NATIVE}


def family_options(host, snapshot=None):
    # Only family entries vary with the host. Rebuild everything else from the revision.
    options = MODEL_OPTIONS_V10[host]
    native = native_catalog() if snapshot is None else snapshot
    if native is None:
        return {**options, **OFFLINE_NATIVE}
    result = {key: value for key, value in options.items() if not MODEL.fullmatch(key)}
    if not isinstance(native, dict):
        raise ValueError("MODEL_OPTIONS_INVALID")
    for name, levels in native.items():
        if MODEL.fullmatch(name) and not is_retired_model(name):
            if not isinstance(levels, (list, tuple)):
                raise ValueError("MODEL_OPTIONS_INVALID")
            result[name] = tuple(level for level in GRAPH_EFFORTS if level in levels)
    return result


def selected_dispatch_model(host: str, model: str, effort: str, revision: Optional[int] = None, *, options=None) -> str:
    """Resolve a human selection without treating recommendations as requirements."""
    catalog_for(host)
    if revision is None or revision == CURRENT_CATALOG_REVISIONS[host]:
        require_active_model(model)
    if options is None:
        options = model_options(host, revision)
    if effort in options.get(model, ()):
        return model
    if revision in (None, 13) and host in ("codex", "codex-astra") and MODEL.fullmatch(model):
        raise ValueError("MODEL_ASSIGNMENT_INVALID")
    return dispatch_model(host, model, effort)


def recommended_assignment(host: str, workload: str, revision: Optional[int] = None, *, options=None) -> Tuple[str, str]:
    """Catalog suggestions; actual assignments remain subject to human approval."""
    catalog_for(host)
    if revision is None:
        revision = CURRENT_CATALOG_REVISIONS[host]
    if revision == 13 and host in ("codex", "codex-astra"):
        if options is None:
            options = model_options(host, revision)
        if workload == "helper":
            return latest(options, "sol", "low"), "low"
        if host == "codex":
            return latest(options, "sol", "xhigh"), "xhigh"
        effort = "high" if workload == "review" else "medium"
        return latest(options, "astra", effort), effort
    if workload == "helper":
        if host == "claude" and revision == 4:
            return "claude-sonnet-5-5", "low"
        if revision in {8, 9, 10, 11, 12} and host in {"codex", "codex-astra"}:
            return "gpt-6.1-sol", "low"
        if revision in {6, 7} and host in {"codex", "codex-astra"}:
            return recommended_assignment(host, "implementation", revision)
        return {"claude": ("claude-sonnet-5", "low"),
                "cursor": ("gemini-3.8-flash", "low")}.get(
                    host, ("gpt-5.6-luna" if revision == 3 else "gpt-6-luna",
                           "low" if revision in {3, 4} else "max"))
    if host == "codex" and revision in {11, 12}:
        return "gpt-6.1-sol", "xhigh"
    if host == "claude" and revision == 4:
        model = "claude-opus-5-5"
    elif host == "codex" and revision in {7, 8, 9, 10}:
        model = "gpt-6.1-sol"
    else:
        model = {"claude": "claude-opus-5", "cursor": "grok-4.7",
                 "codex": "gpt-5.6-sol" if revision == 3 else "gpt-6-sol",
                 "codex-astra": "gpt-6-astra"}[host]
    return model, "high" if workload == "review" else "medium"


def model_options(host: str, revision: Optional[int] = None, *, snapshot=None) -> Dict[str, Tuple[str, ...]]:
    catalog_for(host)
    if revision is None:
        revision = CURRENT_CATALOG_REVISIONS[host]
    if (host == "claude" and revision == 4) or (host == "cursor" and revision == 5):
        return {**CURRENT_MODEL_OPTIONS[host], **CLAUDE_55_OPTIONS}
    if revision == 13 and host in ("codex", "codex-astra"):
        return family_options(host, snapshot)
    if host == "codex" and revision == 12:
        return {**MODEL_OPTIONS_V10[host], **CODEX_62_OPTIONS}
    if revision == 3:
        options = MODEL_OPTIONS_V3
    elif revision in {2, 4, 5, 6}:
        options = CURRENT_MODEL_OPTIONS if host == "cursor" and revision == 4 else MODEL_OPTIONS_V6
    elif revision == 7:
        options = MODEL_OPTIONS_V7
    elif revision == 9:
        options = MODEL_OPTIONS_V9
    elif revision in {10, 11}:
        options = MODEL_OPTIONS_V10
    else:
        options = CURRENT_MODEL_OPTIONS
    return dict(options[host])


def known_hosts() -> Tuple[str, ...]:
    return tuple(sorted(HOST_MATRIX))


def catalog_for(host: str) -> Dict[Tuple[str, str], Tuple[str, str, str]]:
    catalog = HOST_MATRIX.get(host)
    if catalog is None:
        raise ValueError("HOST_UNSUPPORTED")
    return catalog


def resolve_row(host: str, intelligence_class: str, requested_effort: str) -> Tuple[str, str, str]:
    row = catalog_for(host).get((intelligence_class, requested_effort))
    if row is None:
        raise ValueError("MODEL_ASSIGNMENT_INVALID")
    return row


def resolve_assignment(host: str, intelligence_class: str, requested_effort: str) -> Tuple[str, str]:
    model, effort, _dispatch = resolve_row(host, intelligence_class, requested_effort)
    return model, effort


def dispatch_model(host: str, model: str, effort: str) -> str:
    for row in catalog_for(host).values():
        if row[0] == model and row[1] == effort:
            return row[2]
    raise ValueError("MODEL_ASSIGNMENT_INVALID")


def classify(host: str, model: str) -> Optional[str]:
    for (intelligence_class, _requested), row in catalog_for(host).items():
        if row[0] == model:
            return intelligence_class
    return None


def economy_effort(host: str) -> str:
    for (intelligence_class, _requested), row in catalog_for(host).items():
        if intelligence_class == "economy":
            return row[1]
    raise ValueError("MODEL_ASSIGNMENT_INVALID")


def supervisor_recommendation(host: str) -> Tuple[str, str, str]:
    catalog_for(host)
    return resolve_row(host, *SUPERVISOR_CLASS[host])


def publication_assignment(host: str) -> Tuple[str, str, str]:
    catalog_for(host)
    return resolve_row(host, *PUBLICATION_CLASS[host])


def dispatch_weight_for(model: str, effort: str, *, historical: bool = False) -> Optional[int]:
    """Return the engine delegation weight for a concrete host model pair."""
    if is_retired_model(model) and not historical:
        return None
    if (model, effort) in MODEL_DISPATCH_WEIGHTS:
        return MODEL_DISPATCH_WEIGHTS[(model, effort)]
    if model == "primary-thread":
        return None
    for host in HOST_MATRIX:
        intelligence_class = classify(host, model)
        if intelligence_class is None:
            continue
        if intelligence_class == "economy":
            return 3 if effort == economy_effort(host) else None
        if intelligence_class == "reasoning":
            return REASONING_DISPATCH_WEIGHTS.get(effort)
    return None


def supported_dispatch_weights() -> Dict[Tuple[str, str], int]:
    weights: Dict[Tuple[str, str], int] = dict(MODEL_DISPATCH_WEIGHTS)
    for catalog in HOST_MATRIX.values():
        for (intelligence_class, _requested), row in catalog.items():
            if is_retired_model(row[0]):
                continue
            if intelligence_class == "economy":
                weights[(row[0], row[1])] = 3
            elif intelligence_class == "reasoning":
                weight = dispatch_weight_for(row[0], row[1])
                if weight is not None:
                    weights[(row[0], row[1])] = weight
    return weights
