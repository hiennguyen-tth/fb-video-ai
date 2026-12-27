"""Nghe thử mọi giọng có sẵn của VieNeu-TTS (và file mẫu trong assets/voices) với cùng 1 câu.

  python scripts/voice_test.py
  python scripts/voice_test.py "Câu bạn muốn nghe thử, nên dài trên mười từ cho tự nhiên."

Kết quả: output/voice_test/<tên-giọng>.wav  (mở Finder và nghe, hoặc: afplay output/voice_test/x.wav)
"""
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

config.VOICE, config.VOICE_REF = "", None  # thử tất cả, không bị giọng trong .env chặn
from app.tts import VieNeuTTS  # noqa: E402
from app.utils import write_wav  # noqa: E402

TEXT = sys.argv[1] if len(sys.argv) > 1 else (
    "Bạn có bao giờ tự hỏi vì sao bầu trời ban ngày lại có màu xanh, "
    "trong khi ánh nắng mặt trời chiếu xuống lại có màu trắng không?"
)


def slug(s):
    s = "".join(c for c in unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
                if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower() or "voice"


out_dir = config.OUTPUT_DIR / "voice_test"
out_dir.mkdir(parents=True, exist_ok=True)
tts = VieNeuTTS()
jobs = [(name, name, None) for _, name in tts.presets()]
jobs += [(f"file {p.stem}", None, str(p)) for p in sorted((config.ROOT / "assets" / "voices").glob("*.wav"))]
if not jobs:
    raise SystemExit("Không lấy được danh sách giọng của VieNeu-TTS")

print(f"\nThử {len(jobs)} giọng với câu: {TEXT}\n")
for label, voice, ref in jobs:
    t0 = time.time()
    tts.use_voice(voice, ref)
    try:
        wav = np.concatenate([w for _, w in tts.synth_scene(TEXT)])
    except Exception as e:  # noqa: BLE001
        print(f"  {label:<22} lỗi: {str(e)[:100]}")
        continue
    out = out_dir / f"{slug(label)}.wav"
    write_wav(out, wav, tts.sample_rate)
    hint = f'VOICE={voice}' if voice else f'VOICE_REF={Path(ref).relative_to(config.ROOT)}'
    print(f"  {label:<22} -> {out.name:<26} ({time.time() - t0:.0f}s)   {hint}")

print(f"\nXong. Nghe trong thư mục: {out_dir}")
print("Ưng giọng nào thì copy dòng VOICE=... (hoặc VOICE_REF=...) tương ứng vào file .env")
if sys.platform == "darwin":
    subprocess.run(["open", str(out_dir)])
