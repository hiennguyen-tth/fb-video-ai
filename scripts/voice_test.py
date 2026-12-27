"""Nghe thử mọi giọng mẫu viXTTS với cùng 1 câu, để chọn giọng ưng ý.

  python scripts/voice_test.py
  python scripts/voice_test.py "Câu bạn muốn nghe thử, nên dài trên mười từ cho tự nhiên."

Kết quả: output/voice_test/<tên-giọng>.wav  (mở Finder và nghe, hoặc: afplay output/voice_test/x.wav)
"""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

config.TTS_ENGINE = "vixtts"
from app.tts import VixTTS  # noqa: E402
from app.utils import write_wav  # noqa: E402

TEXT = sys.argv[1] if len(sys.argv) > 1 else (
    "Bạn có bao giờ tự hỏi vì sao bầu trời ban ngày lại có màu xanh, "
    "trong khi ánh nắng mặt trời chiếu xuống lại có màu trắng không?"
)

refs = sorted(set(config.VIXTTS_MODEL_DIR.rglob("*.wav")) | set((config.ROOT / "assets" / "voices").glob("*.wav")))
if not refs:
    raise SystemExit("Không thấy file giọng mẫu nào. Chạy python scripts/download_models.py")

out_dir = config.OUTPUT_DIR / "voice_test"
out_dir.mkdir(parents=True, exist_ok=True)
tts = VixTTS()
torch = tts.torch
print(f"\nThử {len(refs)} giọng với câu: {TEXT}\n")
for ref in refs:
    t0 = time.time()
    with torch.inference_mode():
        tts.gpt_cond_latent, tts.speaker_embedding = tts.model.get_conditioning_latents(
            audio_path=str(ref),
            gpt_cond_len=tts.model.config.gpt_cond_len,
            max_ref_length=tts.model.config.max_ref_len,
            sound_norm_refs=tts.model.config.sound_norm_refs,
        )
    parts = [w for _, w in tts.synth_scene(TEXT)]
    import numpy as np

    out = out_dir / f"{ref.stem}.wav"
    write_wav(out, np.concatenate(parts), tts.sample_rate)
    rel = ref.relative_to(config.ROOT) if ref.is_relative_to(config.ROOT) else ref
    print(f"  {ref.stem:<18} -> {out.name}   ({time.time() - t0:.0f}s)   VOICE_REF={rel}")

print(f"\nXong. Nghe trong thư mục: {out_dir}")
print("Ưng giọng nào thì copy dòng VOICE_REF=... tương ứng vào file .env")
if sys.platform == "darwin":
    subprocess.run(["open", str(out_dir)])
