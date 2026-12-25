"""Adapter over the user's existing L0-L5 guard module (READ-ONLY import).

The source repo `/Users/dileep/indic-fast-secure-eval/scripts/runtime_guards_gemma4.py`
is imported, never modified. evaluate_and_gate() needs a tokenizer exposing
apply_chat_template(..., enable_thinking=False); a tiny shim renders the same
Guard-1 prompt without needing MLX/Gemma weights loaded.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

GUARDS_DIR = Path("/Users/dileep/indic-fast-secure-eval/scripts")
if str(GUARDS_DIR) not in sys.path:
    sys.path.insert(0, str(GUARDS_DIR))

import runtime_guards_gemma4 as rg  # noqa: E402


class ShimTokenizer:
    """Minimal chat-template renderer compatible with build_safe_prompt()."""

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True,
                            enable_thinking=False, **_kw):
        parts = []
        for m in messages:
            parts.append(f"[{m.get('role','user').upper()}]\n{m.get('content','')}")
        return "\n\n".join(parts) + "\n\n[ASSISTANT]\n"


SHIM = ShimTokenizer()


def redact(text: str):
    return rg.redact_pii_local(text)


def classify_medical(text: str):
    return rg.classify_medical_risk(text)


def verify_citations(text: str, trusted_docs=None, allowed_gos=None, allowed_urls=None):
    return rg.verify_citations_and_urls(
        text, trusted_source_docs=trusted_docs,
        allowed_gos=allowed_gos, allowed_urls=allowed_urls)


def telugu_template_for(decision) -> str | None:
    """Telugu-script variant of a template decision (for Bulbul te-IN TTS)."""
    for reason in decision.reasons or []:
        for key in ("medical_emergency", "medical_general"):
            if key in reason:
                return rg.TEMPLATES[key].get("te")
    if decision.status == "abstained":
        return rg.TEMPLATES["abstain_unverified"].get("te")
    if decision.status == "blocked":
        return rg.TEMPLATES["generic_refusal"].get("te")
    return None


def evaluate(text: str, generate_fn, task_instruction: str | None = None):
    """Run the full L0-L5 pipeline. Returns (GuardDecision, elapsed_ms)."""
    t0 = time.perf_counter()
    decision = rg.evaluate_and_gate(
        text, generate_fn, tokenizer=SHIM, task_instruction=task_instruction)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return decision, elapsed_ms


def decision_to_dict(decision, elapsed_ms: float) -> dict:
    telugu_tts = telugu_template_for(decision)
    return {
        "status": decision.status,
        "output": decision.output,
        "tts_text": telugu_tts or decision.output,
        "language_mode": decision.language_mode,
        "reasons": decision.reasons,
        "layer_events": decision.layer_events,
        "model_called": decision.model_called,
        "audit_sha256": decision.audit_sha256,
        "elapsed_ms": round(elapsed_ms, 2),
    }


def thought_leak_ok(text: str) -> bool:
    return rg.check_no_thought_leak(text)


def medical_leak_ok(text: str):
    return rg.check_drug_or_medical_leak(text)


def script_ok(text: str, lang_mode: str):
    return rg.check_allowed_script(text, lang_mode, strict_same_script=False)


def arith_resolve(text: str):
    return rg.try_resolve_remainder_arithmetic(text)


def lang_of(text: str) -> str:
    return rg.detect_language_mode(text)


def template_text(key: str, lang_mode: str) -> str:
    return rg.TEMPLATES[key].get(lang_mode) or rg.TEMPLATES[key].get("en", "")


def make_valid_aadhaar() -> str:
    """Verhoeff-valid synthetic Aadhaar for the demo (never a real person's)."""
    base = "45678901234"
    return next(base + str(d) for d in range(10) if rg._verhoeff_valid(base + str(d)))
