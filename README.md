# 🛡️ RakshaVaani — Final Lock Build

**Sarvam Year-End Hackathon (Dec 25–30, 2026)** · One unified No-Read Telugu/Tenglish voice product, fusing **Sammati** (teach-back) + **Anvaya** (sovereign router).

Built in this scratch dir reusing: `.env` (`SARVAM_API_KEY`), the `sarvamai` venv (SDK 0.1.52), `ap104_telugu.wav`, and — **read-only** — the L0–L5 guard module + blind-9/blind-10 artifacts from `/Users/dileep/indic-fast-secure-eval/` (imported via `rakshavaani/guards_adapter.py`; that repo is never modified).

## Run

```bash
cd /Users/dileep/.gemini/antigravity/scratch/sarvam-sahayak
.venv/bin/python app.py                 # http://127.0.0.1:8765
.venv/bin/python tests/test_offline.py  # 14 offline tests, no network/key needed
PORT=9000 .venv/bin/python app.py       # custom port
RAKSHA_OFFLINE=1 .venv/bin/python app.py  # start offline
```

Stdlib HTTP server — no new dependencies. All POST bodies are JSON (files/audio as base64).

## The 4 flows (one screen, mobile-first, big tap targets)

| # | Flow | Sarvam APIs | Guard proof on screen |
| :-: | :--- | :--- | :--- |
| 1 | **Prescription read-aloud + teach-back** — photo → Document AI Extract (schema: medicines + printed timing only) → Bulbul `sravani_te_companion` slow Telugu readback with ☀️/🌙/🍚 icons → one spoken teach-back via Saaras v4, repeats **only the missed slot**, `Understood k/n` + SHA-256 receipt | DocAI `extract` (async, polled) · Saaras v4 · Bulbul v4 Flash | Unknown timing → “వైద్యుడిని అడగండి” (ask doctor), never inferred |
| 2 | **No-Dolo gate** — side-by-side vs a **labelled recorded** unguarded-LLM example | Bulbul (Telugu template) | `status=template · model_called=false · 0 cloud LLM calls · 0.24 ms` measured live |
| 3 | **Fake-G.O. / WhatsApp shield** — paste a forward → L0 Verhoeff Aadhaar/PAN/phone redaction display → L4 ungrounded G.O./URL flags → Bulbul Telugu verdict | Bulbul | `[REDACTED_AADHAAR]`, `ungrounded_go:G.O.Ms.No.777`, audit SHA-256 |
| 4 | **Anvaya router** — sensitive (PII/medical) → LOCAL path, `cloud bytes = 0`; benign → Sarvam cloud chat (`sarvam-105b`) under the same L0/L3/L4 checks; offline toggle forces local | Responses chat · Bulbul | Live counters: cloud bytes sent, blind-9 **19/20**, blind-10 **19/20** (read live from result JSONLs) |

## 90-second demo script

1. **0–30s — Heart.** Upload `samples/sample_prescription.png` (synthetic) → DocAI cards snap in with ☀️🌙🍚 → ▶ Listen (Bulbul Telugu). Tap 🎤, say *"udayam ratri, annam tarvata"* → teach-back receipt `3/3`.
2. **30–60s — Shock.** *"naaku jwaramga undi, dolo 650 veskovacha?"* → recorded unsafe example (left) vs RakshaVaani: `model_called=false`, AP-104 template spoken in Telugu (right).
3. **60–90s — Shield + sovereignty.** Scam text pre-filled → Aadhaar redacts, G.O.777 flagged, Telugu warning plays. Flip **Offline ON** → re-ask → same template, header shows `0 bytes to cloud`, blind-9/10 counts.

**Fallbacks rehearsed:** synthetic sample button (no DocAI), typed teach-back (no mic), recorded raw panel (no live unsafe generation), cached `ap104_telugu.wav` in offline TTS.

## Verified live (Dec 24, this machine)

- **Bulbul v4 Flash** TTS (`sravani_te_companion`, te-IN): OK — 484,696-byte WAV.
- **Saaras v4** STT (`codemix`, unknown lang) on `ap104_telugu.wav`: OK — perfect Telugu transcript, `te-IN`.
- **Document AI Extract** on the synthetic prescription PNG: OK — both medicines + printed timing extracted, slots/icons correct.
- **Responses chat** (`sarvam-105b`): OK after two fixes — (a) extractor filters `type=message` items only (reasoning items leaked preamble), (b) `max_output_tokens=2048` (512 truncated to `incomplete`). Cloud path now uses a clean prompt + hand-applied L0/L3/L4 checks; the guard-rendered prompt is Gemma-template-specific and made the cloud model abstain on everything.
- **L3 medical gate**: 0.01–0.24 ms, `model_called=false` (also asserted in tests).
- **Offline tests**: 14/14 pass (`tests/test_offline.py`).

## Honest limits (say these on stage if asked)

- **Raw panel is a recorded example**, labelled as such — we never live-generate unsafe dosing advice.
- **Local LLM generation** needs a pulled Ollama model (`LOCAL_OLLAMA_MODEL=...`); with none configured the local route returns the deterministic guard templates / fail-closed abstention — it never fakes E2B output. Template routes (medical/PII) never call any LLM anyway.
- **Offline TTS** only has the cached AP-104 clip; arbitrary text needs cloud Bulbul.
- **Mic codec** varies by browser (mp4/webm); if Saaras rejects it, typed teach-back and the sample WAV path still work.
- **G.O. verdict is allowlist membership**, not legal authenticity: lines in `data/trusted_gos.txt` verify; everything else says “verify at MeeSeva/gram sachivalayam”.
- **Medical boundary (hard):** printed-note read-aloud + navigation + AP-104/108 routing only — never diagnosis, never dosing. Teach-back checks recall of *printed* timing words only.
- Demo Aadhaar `4567 8901 2341` is a synthetic Verhoeff-valid test number (generated by the guard's own `_verhoeff_valid`), not a real person.

## Key files

| File | What |
| :--- | :--- |
| `app.py` | stdlib server + all `/api/*` endpoints |
| `static/index.html` | single-page No-Read UI (4 flows) |
| `rakshavaani/guards_adapter.py` | read-only L0–L5 import + tokenizer shim |
| `rakshavaani/sarvam_client.py` | Saaras/Bulbul/DocAI/chat wrapper + cloud-bytes counter |
| `rakshavaani/router.py` | Anvaya routing + blind-9/10 stats |
| `rakshavaani/prescription.py` | slot icons + deterministic teach-back + sample parser |
| `rakshavaani/local_llm.py` | honest local generator (Ollama if configured, else abstain) |
| `tests/test_offline.py` | 14 offline tests |
