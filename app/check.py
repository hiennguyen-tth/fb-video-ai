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
    if config.TTS_ENGINE == "vieneu":
        try:
            import vieneu  # noqa: F401
            ok("VieNeu-TTS", True, f"({config.TTS_MODEL}, model tự tải lần đầu chạy)")
        except ImportError:
            ok("VieNeu-TTS", False, "pip install -r requirements-tts.txt")
    else:
        ok(config.TTS_ENGINE, True)
    print("\nRà soát cấu hình theo lượt xem: python -m app.audit")


if __name__ == "__main__":
    main()
