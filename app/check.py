"""Kiểm tra nhanh các key/provider: python -m app.check"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from app import images, llm  # noqa: E402


def ok(name, good, note=""):
    print(f"  [{'OK' if good else '--'}] {name} {note}")


def main():
    print("Công cụ:")
    ok("ffmpeg", bool(shutil.which("ffmpeg")))
    print("LLM:")
    msg = [{"role": "user", "content": 'Trả về JSON {"ok": true}'}]
    for p in config.LLM_PROVIDERS:
        try:
            llm.parse_json(llm.chat(p, msg, 0))
            ok(p, True)
        except Exception as e:  # noqa: BLE001
            ok(p, False, str(e)[:120])
    print("Ảnh:")
    with tempfile.TemporaryDirectory() as d:
        for name, fn in images.PROVIDERS.items():
            if name not in config.IMAGE_PROVIDERS:
                continue
            try:
                images.to_vertical(fn("a red apple on a wooden table", 1), Path(d) / "x.jpg")
                ok(name, True)
            except Exception as e:  # noqa: BLE001
                ok(name, False, str(e)[:120])
    print("Giọng:")
    if config.TTS_ENGINE == "vixtts":
        try:
            import TTS  # noqa: F401
            ok("thư viện TTS", True)
        except ImportError:
            ok("thư viện TTS", False, "pip install -r requirements-tts.txt")
        ok("model viXTTS", (config.VIXTTS_MODEL_DIR / "model.pth").exists(), str(config.VIXTTS_MODEL_DIR))
    else:
        ok(config.TTS_ENGINE, True)


if __name__ == "__main__":
    main()
