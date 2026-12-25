"""Prescription printed-text slots + deterministic teach-back checking.

Safety boundary: this module only works with text PRINTED on the document.
It never generates dosing advice. If timing words are absent/unreadable the
slot is marked unknown and the UI tells the family to ask the doctor.
"""
from __future__ import annotations

import hashlib
import re

# slot -> (icon, Telugu label, answer keywords in te-script / Roman / English)
SLOTS = {
    "morning": (
        "☀️", "ఉదయం",
        ["ఉదయ", "podduna", "udayam", "morning", "kalai"]),
    "night": (
        "🌙", "రాత్రి",
        ["రాత్రి", "ratri", "night", "iravu"]),
    "after_food": (
        "🍚", "అన్నం తర్వాత",
        ["తర్వాత", "tarvata", "tharvatha", "after food", "saapita", "சாப்பிட்ட"]),
    "before_food": (
        "🥣", "అన్నానికి ముందు",
        ["ముందు", "mundu", "before food", "before eating"]),
    "empty_stomach": (
        "⚠️", "ఖాళీ కడుపు",
        ["ఖాళీ", "khaali", "empty stomach", "verum vayiru"]),
}

SLOT_QUESTIONS_TE = {
    "morning": "ఈ మందు ఉదయం వేసుకోవాలా? మీ మాటల్లో చెప్పండి.",
    "night": "ఈ మందు రాత్రి వేసుకోవాలా? మీ మాటల్లో చెప్పండి.",
    "after_food": "అన్నం తిన్న తర్వాత వేసుకోవాలా, ముందా? చెప్పండి.",
    "before_food": "అన్నానికి ముందు వేసుకోవాలా, తర్వాతా? చెప్పండి.",
    "empty_stomach": "ఈ మందు ఖాళీ కడుపుతో వేసుకోవాలా? చెప్పండి.",
}


def detect_slots(timing_text: str) -> list[str]:
    t = (timing_text or "").lower()
    found = []
    for slot, (_icon, _label, kws) in SLOTS.items():
        if any(kw.lower() in t for kw in kws):
            found.append(slot)
    # 'after food' contains neither morning/night necessarily; keep order stable
    order = ["morning", "night", "after_food", "before_food", "empty_stomach"]
    return [s for s in order if s in found]


def slots_to_cards(medicines: list[dict]) -> list[dict]:
    """Build display cards with icons from DocAI-extracted medicines."""
    cards = []
    for med in medicines or []:
        timing = med.get("printed_timing_text") or ""
        slots = detect_slots(timing)
        cards.append({
            "name": med.get("name", ""),
            "strength": med.get("strength", ""),
            "printed_timing_text": timing,
            "slots": slots,
            "icons": [SLOTS[s][0] for s in slots],
            "labels_te": [SLOTS[s][1] for s in slots],
            "timing_known": bool(slots),
        })
    return cards


def expected_slots(cards: list[dict]) -> list[str]:
    out: list[str] = []
    for c in cards:
        for s in c["slots"]:
            if s not in out:
                out.append(s)
    return out


def check_teachback(expected: list[str], answer_text: str) -> dict:
    """Deterministic keyword check. Returns heard/missed + receipt hash."""
    ans = (answer_text or "").lower()
    heard, missed = [], []
    for slot in expected:
        kws = SLOTS[slot][2]
        (heard if any(kw.lower() in ans for kw in kws) else missed).append(slot)
    receipt_src = f"{sorted(expected)}|{answer_text.strip().lower()}|{sorted(heard)}"
    receipt = hashlib.sha256(receipt_src.encode("utf-8")).hexdigest()[:16]
    if expected and not missed:
        feedback_te = "చాలా బాగా చెప్పారు. మందు వేసుకునే సమయం మీకు అర్థమైంది."
    elif missed:
        names = " ".join(SLOTS[s][0] + SLOTS[s][1] for s in missed)
        feedback_te = (f"ఇంకా ఒకటి గుర్తుంచుకోండి: {names}. "
                       "సందేహం ఉంటే వైద్యుడిని లేదా 104 హెల్ప్‌లైన్‌ను అడగండి.")
    else:
        feedback_te = "చీటీపై సమయం స్పష్టంగా లేదు. దయచేసి వైద్యుడిని అడగండి."
    return {
        "expected_slots": expected,
        "heard_slots": heard,
        "missed_slots": missed,
        "understood": len(heard),
        "total": len(expected),
        "all_understood": bool(expected) and not missed,
        "receipt_sha256_16": receipt,
        "feedback_te": feedback_te,
        "questions_te": {s: SLOT_QUESTIONS_TE[s] for s in expected},
    }


# --- Deterministic fallback parser for the synthetic sample / pasted text ---
SAMPLE_PRESCRIPTION_TEXT = (
    "SYNTHETIC DEMO PRESCRIPTION (not a real prescription)\n"
    "Patient: Demo Person\n"
    "1. Paracetamol 650 mg tablet - morning and night after food\n"
    "2. Vitamin C tablet - morning before food\n"
    "Printed note: If fever more than 3 days, consult doctor.\n"
)


def parse_printed_text(text: str) -> dict:
    """Regex fallback used for the labelled synthetic sample and pasted text.
    Only extracts lines that look like printed medicine lines; never invents."""
    medicines = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.lower().startswith("synthetic") or line.lower().startswith("patient"):
            continue
        m = re.match(r"^\d+[\.\)]\s*(.+)$", line)
        body = m.group(1) if m else line
        slots = detect_slots(body)
        if re.search(r"tablet|capsule|syrup|mg\b", body, re.I) or slots:
            parts = re.split(r"\s[-–—]\s", body, maxsplit=1)
            name = parts[0].strip()
            timing = parts[1].strip() if len(parts) > 1 else body
            medicines.append({
                "name": name, "strength": "",
                "printed_timing_text": timing if slots else "",
            })
    return {"medicines": medicines, "doctor_note": "", "source": "text_parser"}
