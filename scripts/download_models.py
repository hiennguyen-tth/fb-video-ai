"""Tải model viXTTS (~1.9GB) về models/viXTTS."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

try:
    from huggingface_hub import hf_hub_download, snapshot_download
except ImportError:
    raise SystemExit("Chưa cài huggingface_hub: pip install -r requirements-tts.txt")

target = config.VIXTTS_MODEL_DIR
target.mkdir(parents=True, exist_ok=True)

print(f"Tải capleaf/viXTTS -> {target} (lần đầu ~1.9GB)...")
snapshot_download(repo_id="capleaf/viXTTS", local_dir=str(target))

if not (target / "speakers_xtts.pth").exists():
    print("Tải speakers_xtts.pth từ coqui/XTTS-v2...")
    hf_hub_download(repo_id="coqui/XTTS-v2", filename="speakers_xtts.pth", local_dir=str(target))

need = ["model.pth", "config.json", "vocab.json"]
missing = [f for f in need if not (target / f).exists()]
if missing:
    raise SystemExit(f"Thiếu file sau khi tải: {missing}")
samples = [p.name for p in target.rglob("*.wav")]
print("OK. Giọng mẫu có sẵn:", ", ".join(samples) or "(không có - hãy đặt file wav vào assets/voices/)")
print("Lưu ý: viXTTS dùng giấy phép Coqui Public Model License (chỉ phi thương mại).")
