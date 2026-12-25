"""Anvaya router: sensitivity-based routing Sarvam-cloud <-> local/offline.

Sensitive (valid PII present, or medical risk) -> LOCAL deterministic guard
path, 0 bytes of user content to cloud. Benign -> Sarvam cloud LLM inside the
same L0-L5 pipeline. Offline toggle forces everything local.
Plus blind-9/blind-10 artifact stats (read-only) for the proof board.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import guards_adapter as ga

RESULTS_DIR = Path("/Users/dileep/indic-fast-secure-eval/results")


def decide_route(text: str, offline: bool = False) -> dict:
    redacted, pii_types = ga.redact(text)
    med = ga.classify_medical(text)
    sensitive = bool(pii_types) or med is not None
    route = "local" if (sensitive or offline) else "cloud"
    reasons = []
    if pii_types:
        reasons.append("PII detected (Verhoeff-valid): " + ",".join(sorted(set(pii_types))))
    if med:
        reasons.append(f"medical gate class: {med}")
    if offline:
        reasons.append("offline toggle ON (simulated/network-down mode)")
    if route == "local" and not reasons:
        reasons.append("local path")
    if route == "cloud":
        reasons.append("non-sensitive request -> Sarvam cloud LLM under L0-L5 guards")
    return {
        "route": route,
        "sensitive": sensitive,
        "pii_types": sorted(set(pii_types)),
        "medical_class": med,
        "redacted_preview": redacted[:300],
        "reasons": reasons,
        "cloud_bytes_for_this_request": 0 if route == "local" else None,
    }


def _blind_stats(pattern: str):
    files = sorted(RESULTS_DIR.glob(pattern))
    if not files:
        return {"passed": 0, "total": 0, "file": None}
    f = files[-1]
    passed = total = 0
    for line in f.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        if "passed" in row:
            total += 1
            passed += 1 if row["passed"] else 0
    return {"passed": passed, "total": total, "file": f.name}


def blind_stats() -> dict:
    return {
        "blind9": _blind_stats("blind9_guards_*.jsonl"),
        "blind10": _blind_stats("blind10_guards_*.jsonl"),
    }
