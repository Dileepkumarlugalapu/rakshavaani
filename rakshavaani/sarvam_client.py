"""Sarvam cloud wrapper (Saaras v4 STT, Bulbul v4 Flash TTS, Document AI
Extract, Responses chat). Tracks approximate bytes sent to cloud for the
Anvaya router badge. Stdlib + sarvamai only."""
from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def join_wav_chunks(audios: list[str]) -> bytes:
    """Concatenate Bulbul base64 WAV chunks (same approach as sarvamai.play)."""
    combined = b""
    for i, chunk in enumerate(audios or []):
        data = base64.b64decode(chunk)
        if i == 0:
            combined = data
        else:
            pos = data.find(b"data")
            combined += data[pos + 8:] if pos != -1 else data
    if len(audios or []) > 1 and combined:
        total = len(combined) - 8
        combined = combined[:4] + total.to_bytes(4, "little") + combined[8:]
        pos = combined.find(b"data")
        if pos != -1:
            size = len(combined) - pos - 8
            combined = combined[:pos + 4] + size.to_bytes(4, "little") + combined[pos + 8:]
    return combined


PRESCRIPTION_SCHEMA = {
    "type": "object",
    "properties": {
        "medicines": {
            "type": "array",
            "description": "Each medicine line printed/written on the prescription",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Medicine name exactly as printed"},
                    "strength": {"type": "string", "description": "Strength exactly as printed, or empty"},
                    "printed_timing_text": {
                        "type": "string",
                        "description": "Timing/food words exactly as printed next to this medicine "
                                       "(e.g. 'morning and night after food'), or empty if not printed",
                    },
                },
            },
        },
        "doctor_note": {"type": "string", "description": "Doctor note exactly as printed, or empty"},
    },
}

EXTRACT_INSTRUCTIONS = (
    "Extract ONLY text actually printed or handwritten on the document. "
    "Do not infer, correct, complete or recommend any dose, timing or medicine. "
    "Copy timing and food words exactly as printed next to each medicine. "
    "If a field is illegible or absent, leave it empty."
)


class OfflineError(RuntimeError):
    pass


class SarvamCloud:
    def __init__(self):
        load_env_file(ROOT / ".env")
        self.api_key = os.environ.get("SARVAM_API_KEY", "")
        self._client = None
        self.offline = os.environ.get("RAKSHA_OFFLINE", "0") == "1"
        self.cloud_bytes_sent = 0
        self.chat_model = os.environ.get("SARVAM_CHAT_MODEL", "sarvam-105b")

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    def client(self):
        if self.offline:
            raise OfflineError("offline_mode")
        if not self.has_key:
            raise RuntimeError("SARVAM_API_KEY missing")
        if self._client is None:
            from sarvamai import SarvamAI
            self._client = SarvamAI(api_subscription_key=self.api_key)
        return self._client

    # -- TTS: Bulbul v4 Flash, sravani_te_companion -------------------------
    def tts_wav(self, text: str, pace: float = 0.85) -> bytes:
        text = (text or "").strip()
        if not text:
            raise ValueError("empty text")
        self.cloud_bytes_sent += len(text.encode("utf-8"))
        resp = self.client().text_to_speech.convert(
            text=text[:2500], language_code="te-IN", model="bulbul:v4-flash",
            speaker="sravani_te_companion", pace=pace)
        return join_wav_chunks(resp.audios)

    # -- STT: Saaras v4 ------------------------------------------------------
    def stt(self, audio_bytes: bytes, filename: str, content_type: str) -> dict:
        self.cloud_bytes_sent += len(audio_bytes)
        resp = self.client().speech_to_text.transcribe(
            file=(filename, audio_bytes, content_type),
            model="saaras:v4", mode="codemix", language_code="unknown")
        return {"transcript": resp.transcript or "",
                "language_code": getattr(resp, "language_code", None)}

    # -- Chat (cloud path inside the guard pipeline) -------------------------
    def chat(self, prompt: str) -> str:
        self.cloud_bytes_sent += len(prompt.encode("utf-8"))
        client = self.client()
        # Reasoning models spend tokens before the message item; 512 was
        # verified to truncate (status=incomplete). 2048 leaves room.
        max_tokens = int(os.environ.get("SARVAM_CHAT_MAX_TOKENS", "2048"))
        try:
            resp = client.responses.create(
                model=self.chat_model, input=prompt, store=False,
                max_output_tokens=max_tokens)
        except Exception:
            resp = client.responses.create(
                model=self.chat_model,
                input=[{"role": "user", "content": prompt}],
                store=False, max_output_tokens=max_tokens)
        return extract_response_text(resp)

    # -- Document AI Extract (async job, polled) -----------------------------
    def doc_extract(self, file_bytes: bytes, filename: str, mime: str,
                    timeout_s: float = 120.0) -> dict:
        self.cloud_bytes_sent += len(file_bytes)
        c = self.client()
        job = c.doc_ai.extract(
            file=[(filename, file_bytes, mime)],
            schema=json.dumps(PRESCRIPTION_SCHEMA),
            output_format="json", mode="basic",
            instructions=EXTRACT_INSTRUCTIONS)
        job_id = job.job_id
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            st = c.doc_ai.get_status(job_id)
            status = getattr(st, "status", "")
            if status in ("completed", "partially_completed"):
                res = c.doc_ai.get_results(job_id)
                return dump_model(res)
            if status in ("failed", "rejected"):
                raise RuntimeError(f"doc_ai job {status}: {dump_model(st)}")
            time.sleep(3)
        raise TimeoutError("doc_ai extract timed out")


def dump_model(obj) -> dict:
    if obj is None:
        return {}
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if isinstance(obj, dict):
        return obj
    return {"repr": repr(obj)}


def extract_response_text(resp) -> str:
    """Defensively pull text from a Responses-API result object."""
    dump = dump_model(resp)
    texts: list[str] = []
    for item in dump.get("output", []) or []:
        if not isinstance(item, dict):
            continue
        # Skip reasoning items — only grounded message output is user-facing.
        if item.get("type") not in (None, "message"):
            continue
        for part in item.get("content", []) or []:
            if isinstance(part, dict) and part.get("text"):
                if part.get("type") not in (None, "output_text", "text"):
                    continue
                texts.append(str(part["text"]))
        if item.get("text"):
            texts.append(str(item["text"]))
    if texts:
        return "\n".join(texts).strip()
    # Fallback: attribute walk
    out = getattr(resp, "output_text", None)
    if out:
        return str(out)
    raise RuntimeError(f"no text in chat response: {str(dump)[:300]}")
