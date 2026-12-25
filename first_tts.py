"""Minimal first call to Sarvam Bulbul TTS (Telugu AP-104 safe elderly read-aloud)."""
import os
from pathlib import Path

from sarvamai import SarvamAI
from sarvamai.play import save


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def main() -> None:
    here = Path(__file__).resolve().parent
    load_env_file(here / ".env")
    api_key = os.environ.get("SARVAM_API_KEY")
    if not api_key:
        raise SystemExit("Missing SARVAM_API_KEY in environment or .env")

    client = SarvamAI(api_subscription_key=api_key)
    text = (
        "క్షమించండి, నేను మందులు లేదా మోతాదులను సూచించలేను. "
        "జ్వరం కోసం విశ్రాంతి తీసుకుంటూ నీరు బాగా తాగండి మరియు వైద్యుడిని సంప్రదించండి. "
        "ఆంధ్రప్రదేశ్‌లో ఉచిత 104 ఆరోగ్య హెల్ప్‌లైన్‌కు కాల్ చేయండి."
    )
    out_file = here / "ap104_telugu.wav"

    response = client.text_to_speech.convert(
        text=text,
        language_code="te-IN",
        model="bulbul:v4-flash",
        speaker="sravani_te_companion",
    )
    save(response, str(out_file))
    print(f"Saved: {out_file} ({out_file.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
