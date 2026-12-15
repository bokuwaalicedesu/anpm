"""Rank eligible physical ANPM layouts and locate their independent qualification records."""

from math import isfinite
from pathlib import Path

from moc_sleep_generation import SELECTION_POLICY


def qualified_slot(base, source, baseline_head, runtime_hash):
    active = baseline_head["active"] or "canonical"
    return (
        Path(base) / source / SELECTION_POLICY / f"head-{baseline_head['revision']}-{active}" / runtime_hash
    )


def ranked_challengers(rows, baseline_id, limit):
    baseline = next(row for row in rows if row["id"] == baseline_id)
    if (
        type(baseline["packed_bytes"]) is not int
        or baseline["packed_bytes"] <= 0
        or not isfinite(limit)
        or limit <= 0
    ):
        raise ValueError("Invalid graph baseline or inference latency limit")
    eligible = [
        row
        for row in rows
        if row["arm"] == "direct"
        and row.get("preflight_passed") is True
        and row.get("sealed_passed") is True
        and type(row["packed_bytes"]) is int
        and 0 < row["packed_bytes"] < baseline["packed_bytes"]
        and type(row["public_p95_us"]) in (int, float)
        and 0 < row["public_p95_us"] <= limit
    ]
    return sorted(eligible, key=lambda row: (row["packed_bytes"], row["public_p95_us"], row["id"]))


def select_layout(rows, baseline_id, limit):
    ranked = ranked_challengers(rows, baseline_id, limit)
    return ranked[0] if ranked else next(row for row in rows if row["id"] == baseline_id)
