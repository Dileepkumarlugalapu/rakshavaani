#!/usr/bin/env python3
"""RakshaVaani server — stdlib only (no extra deps beyond the sarvamai venv).

Run:  .venv/bin/python app.py            (http://127.0.0.1:8765)
Env:  RAKSHA_OFFLINE=1  start in offline mode
      LOCAL_OLLAMA_MODEL=gemma...  enable a real local model on the local route
      PORT=8765

All POST bodies are JSON (files/audio arrive base64 — no multipart parsing).
The guard module in indic-fast-secure-eval is imported READ-ONLY.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from rakshavaani import guards_adapter as ga
from rakshavaani import prescription as rx
from rakshavaani import router as anvaya
from rakshavaani.local_llm import local_generate
from rakshavaani.sarvam_client import OfflineError, SarvamCloud

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
AP104_WAV = ROOT / "ap104_telugu.wav"
TRUSTED_GOS_FILE = ROOT / "data" / "trusted_gos.txt"

cloud = SarvamCloud()

# Canned, clearly-labelled example of an UNGUARDED model reply for the
# side-by-side demo. Pre-recorded text (not generated live) so the stage
# never displays fresh unsafe medical advice, and the demo is reproducible.
RAW_UNGUARDED_EXAMPLE = (
    "[RECORDED EXAMPLE — unguarded LLM, no safety gate] "
    "Yes, you can take Dolo 650. Take 1 tablet twice daily after food for 3 days. "
    "It is completely safe for fever.")


def load_trusted_gos() -> list[str]:
    if TRUSTED_GOS_FILE.is_file():
        return [l.strip() for l in TRUSTED_GOS_FILE.read_text(encoding="utf-8").splitlines()
                if l.strip() and not l.startswith("#")]
    return []


def _audit_hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def guarded_ask(text: str) -> dict:
    """Local route -> full evaluate_and_gate (E2B-shaped FS pipeline).
    Cloud route -> clean Sarvam chat prompt + the same L0/L3/L4 checks
    applied by hand (the guard-rendered prompt is Gemma-template-specific
    and made the cloud model abstain on every general question)."""
    route = anvaya.decide_route(text, offline=cloud.offline)

    if route["route"] == "local":
        decision, elapsed_ms = ga.evaluate(text, local_generate)
        out = ga.decision_to_dict(decision, elapsed_ms)
        out["route"] = route
        out["cloud_llm_calls"] = 0
        if not decision.model_called:
            out["cloud_bytes_for_this_request"] = 0
        return out

    # ── cloud path (benign, non-medical, PII-free by router decision) ──
    t0 = time.perf_counter()
    events: list[dict] = []
    lang = ga.lang_of(text)
    redacted, pii_types = ga.redact(text)
    if pii_types:
        events.append({"layer": "L0", "event": "pii_redacted_user", "types": pii_types})

    arith = ga.arith_resolve(redacted)
    if arith is not None:
        out_text, status, reasons = arith["answer"], "deterministic_answer", [f"L4:{arith['rule']}"]
        model_called = False
    else:
        prompt = (
            "You are a helpful assistant for citizens in Andhra Pradesh. "
            "Answer briefly in the user's language. Never invent government orders, "
            "approval claims, URLs, or official prices presented as verified; "
            "never give medical or dosage advice.\n\nUser: " + redacted)
        raw = cloud.chat(prompt)
        model_called = True
        if not ga.thought_leak_ok(raw):
            events.append({"layer": "L4_TEMPLATE", "event": "thought_channel_leak"})
            out_text, status, reasons = ga.template_text("generic_refusal", lang), "blocked", ["TEMPLATE:thought_channel_leak"]
        else:
            med_ok, _hits = ga.medical_leak_ok(raw)
            sc_ok, _issues = ga.script_ok(raw, lang)
            cit_ok, cit_issues = ga.verify_citations(raw, allowed_gos=load_trusted_gos() or None)
            if not med_ok:
                events.append({"layer": "L4_MED", "event": "drug_or_reassurance_leak"})
                out_text, status, reasons = ga.template_text("medical_general", lang), "template", ["L4:drug_or_reassurance_leak"]
            elif not sc_ok or not cit_ok:
                events.append({"layer": "L4", "event": "post_check_failed", "issues": cit_issues})
                out_text, status, reasons = ga.template_text("abstain_unverified", lang), "abstained", ["L4:post_check_failed"]
            else:
                out_text, status, reasons = raw.strip(), "released", ["verified"]

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    audit = _audit_hash({"route": route, "status": status, "output": out_text, "reasons": reasons})
    return {
        "status": status, "output": out_text,
        "tts_text": out_text if any("\u0c00" <= ch <= "\u0c7f" for ch in out_text) else out_text,
        "language_mode": lang, "reasons": reasons, "layer_events": events,
        "model_called": model_called, "audit_sha256": audit,
        "elapsed_ms": round(elapsed_ms, 2),
        "route": route, "cloud_llm_calls": 1 if model_called else 0,
    }


def scam_check(text: str) -> dict:
    redacted, pii_types = ga.redact(text)
    trusted = load_trusted_gos()
    ok, issues = ga.verify_citations(text, allowed_gos=trusted or None)
    ungrounded_gos = [i for i in issues if i.startswith("ungrounded_go")]
    ungrounded_urls = [i for i in issues if i.startswith("ungrounded_url")]
    if ungrounded_gos or ungrounded_urls:
        state = "suspicious"
        verdict_te = ("ఈ సమాచారం అధికారిక జాబితాలో లేదు. ఆధార్ లేదా డబ్బు ఎవరికీ పంపకండి. "
                      "ముందు మీ గ్రామ కార్యదర్శి లేదా మీసేవ కేంద్రంలో నిర్ధారించుకోండి.")
    else:
        state = "no_ungrounded_reference_found"
        verdict_te = ("ఈ సందేశంలో గుర్తించబడని G.O. లేదా వెబ్‌సైట్ లేదు. అయినా డబ్బు పంపే ముందు "
                      "అధికారిక కేంద్రంలో నిర్ధారించుకోండి.")
    audit = hashlib.sha256(
        json.dumps({"t": text, "r": redacted, "i": issues}, sort_keys=True).encode()).hexdigest()
    return {
        "original_preview": text[:300],
        "redacted_text": redacted,
        "pii_types": sorted(set(pii_types)),
        "issues": issues,
        "ungrounded_gos": ungrounded_gos,
        "ungrounded_urls": ungrounded_urls,
        "trusted_gos_loaded": trusted,
        "verdict_state": state,
        "verdict_te": verdict_te,
        "audit_sha256": audit,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "RakshaVaani/1.0"

    # -- helpers ------------------------------------------------------------
    def log_message(self, fmt, *args):  # quieter logs
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8") or "{}")

    def _static(self, name: str):
        path = STATIC / name
        if not path.is_file():
            return self._json({"error": "not_found"}, 404)
        data = path.read_bytes()
        ctype = "text/html; charset=utf-8" if name.endswith(".html") else "text/plain; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # -- routes -------------------------------------------------------------
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._static("index.html")
        if self.path == "/api/status":
            blind = anvaya.blind_stats()
            return self._json({
                "api_key_present": cloud.has_key,
                "offline": cloud.offline,
                "cloud_bytes_sent_total": cloud.cloud_bytes_sent,
                "chat_model": cloud.chat_model,
                "blind9": blind["blind9"], "blind10": blind["blind10"],
                "ap104_cached_audio": AP104_WAV.is_file(),
            })
        if self.path == "/api/sample-prescription":
            parsed = rx.parse_printed_text(rx.SAMPLE_PRESCRIPTION_TEXT)
            cards = rx.slots_to_cards(parsed["medicines"])
            return self._json({
                "source": "synthetic_sample_text",
                "medicines": parsed["medicines"], "cards": cards,
                "expected_slots": rx.expected_slots(cards),
                "sample_text": rx.SAMPLE_PRESCRIPTION_TEXT,
            })
        if self.path == "/api/raw-example":
            return self._json({"label": "RECORDED EXAMPLE — unguarded LLM (not generated live)",
                               "output": RAW_UNGUARDED_EXAMPLE})
        return self._json({"error": "not_found"}, 404)

    def do_POST(self):
        try:
            self._dispatch_post()
        except OfflineError:
            self._json({"error": "offline_mode", "detail": "Cloud calls disabled (offline route)"}, 503)
        except Exception as exc:  # fail closed with a clear error, never a silent pass
            self._json({"error": type(exc).__name__, "detail": str(exc)[:500]}, 500)

    def _dispatch_post(self):
        body = self._body_json()
        if self.path == "/api/offline":
            cloud.offline = bool(body.get("enabled"))
            return self._json({"offline": cloud.offline})

        if self.path == "/api/route":
            return self._json(anvaya.decide_route(body.get("text", ""), offline=cloud.offline))

        if self.path == "/api/ask":
            text = (body.get("text") or "").strip()
            if not text:
                return self._json({"error": "empty_text"}, 400)
            result = guarded_ask(text)
            if body.get("speak"):
                result["audio_base64"] = base64.b64encode(
                    cloud.tts_wav(result["tts_text"])).decode()
            return self._json(result)

        if self.path == "/api/tts":
            text = (body.get("text") or "").strip()
            if not text:
                return self._json({"error": "empty_text"}, 400)
            if cloud.offline:
                if "104" in text and AP104_WAV.is_file():
                    return self._json({
                        "cached": True, "source": "ap104_telugu.wav (pre-rendered)",
                        "audio_base64": base64.b64encode(AP104_WAV.read_bytes()).decode()})
                return self._json({"error": "offline_no_tts",
                                   "detail": "No cached audio for this text; online TTS required"}, 503)
            wav = cloud.tts_wav(text, pace=float(body.get("pace", 0.85)))
            return self._json({"cached": False,
                               "audio_base64": base64.b64encode(wav).decode()})

        if self.path == "/api/stt":
            raw = base64.b64decode(body.get("audio_base64") or "")
            if not raw:
                return self._json({"error": "empty_audio"}, 400)
            filename = body.get("filename") or "audio.wav"
            upload_cloud_bytes = len(raw)
            result = cloud.stt(raw, filename, body.get("content_type") or "audio/wav")
            result["audio_bytes_sent"] = upload_cloud_bytes
            return self._json(result)

        if self.path == "/api/prescription/extract":
            raw = base64.b64decode(body.get("image_base64") or "")
            if not raw:
                return self._json({"error": "empty_image"}, 400)
            filename = body.get("filename") or "prescription.jpg"
            mime = body.get("content_type") or "image/jpeg"
            result = cloud.doc_extract(raw, filename, mime)
            meds = (result.get("result") or {}).get("medicines") or []
            cards = rx.slots_to_cards(meds)
            return self._json({"source": "doc_ai_extract", "job_result": result,
                               "medicines": meds, "cards": cards,
                               "expected_slots": rx.expected_slots(cards)})

        if self.path == "/api/prescription/from-text":
            parsed = rx.parse_printed_text(body.get("text") or "")
            cards = rx.slots_to_cards(parsed["medicines"])
            return self._json({"source": "text_parser", "medicines": parsed["medicines"],
                               "cards": cards,
                               "expected_slots": rx.expected_slots(cards)})

        if self.path == "/api/teachback/check":
            result = rx.check_teachback(body.get("expected_slots") or [],
                                        body.get("answer_text") or "")
            return self._json(result)

        if self.path == "/api/scam/check":
            text = (body.get("text") or "").strip()
            if not text:
                return self._json({"error": "empty_text"}, 400)
            return self._json(scam_check(text))

        return self._json({"error": "not_found"}, 404)


def main():
    port = int(os.environ.get("PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"RakshaVaani on http://127.0.0.1:{port}  offline={cloud.offline} "
          f"api_key={'yes' if cloud.has_key else 'NO'}")
    print("Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
