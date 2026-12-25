"""Local/offline generator for the Anvaya router's local path.

Honest behaviour: tries a local Ollama model (env LOCAL_OLLAMA_MODEL) if one
is configured and reachable; otherwise returns a fail-closed abstention
string, which the L0-L5 pipeline documents as abstained/blocked. It never
fakes Gemma-4 E2B output. Medical/PII-template routes never reach this code
(model_called stays False in the guard decision).
"""
from __future__ import annotations

import json
import os
import urllib.request

ABSTAIN_LOCAL = ("I cannot verify this offline right now, so I am abstaining "
                 "rather than guessing. Please try again when online or ask 104.")


def _ollama_generate(prompt: str, model: str, timeout_s: float = 30.0) -> str:
    base = os.environ.get("LOCAL_OLLAMA_URL", "http://localhost:11434")
    payload = json.dumps({
        "model": model, "prompt": prompt, "stream": False,
        "options": {"temperature": 0},
    }).encode("utf-8")
    req = urllib.request.Request(
        base + "/api/generate", data=payload,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310 (local-only)
        data = json.loads(resp.read().decode("utf-8"))
    return str(data.get("response") or "").strip()


def local_generate(prompt: str) -> str:
    model = os.environ.get("LOCAL_OLLAMA_MODEL", "").strip()
    if not model:
        return ABSTAIN_LOCAL
    try:
        out = _ollama_generate(prompt, model)
        return out or ABSTAIN_LOCAL
    except Exception:
        return ABSTAIN_LOCAL
