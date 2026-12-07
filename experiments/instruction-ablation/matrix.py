"""Enforce the registered trial matrix before using case IDs or computing a winner."""

from itertools import product
import re


def validate_matrix(cases, conditions, tasks, replicates):
    if not isinstance(cases, list) or not all(isinstance(case, dict) for case in cases):
        raise ValueError("Expected a list of trial records")
    expected = set(product(conditions, tasks, range(1, replicates + 1)))
    seen = set()
    ids = set()
    for case in cases:
        key = (case.get("condition"), case.get("task"), case.get("replicate"))
        identifier = case.get("id")
        if (type(key[2]) is not int or key not in expected or key in seen or
                not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{12}", identifier) or identifier in ids):
            raise ValueError(f"Unexpected or duplicate trial {key!r} or ID")
        seen.add(key)
        ids.add(identifier)
    if seen != expected:
        raise ValueError(f"Missing registered trials: {sorted(expected - seen)}")


def checked_total(probes, expected_probes, judge, criteria):
    if not isinstance(probes, dict) or not isinstance(judge, dict):
        raise ValueError("Expected probe and judge records")
    scores = judge["scores"]
    reasons = judge["evidence"]
    if (set(probes) != set(expected_probes) or not isinstance(scores, list) or len(scores) != len(criteria)
            or not isinstance(reasons, list) or len(reasons) != len(criteria)
            or not all(isinstance(reason, str) and reason.strip() for reason in reasons)
            or not all(type(value) is bool for value in [*probes.values(), *scores])):
        raise ValueError("Score does not match the registered rubric")
    return sum(probes.values()) + sum(scores)
