#!/usr/bin/env bash
# Cài đặt trên macOS Apple Silicon (M1/M2/M3). Chạy từ thư mục gốc repo: bash scripts/setup_mac.sh
set -euo pipefail

if ! command -v brew >/dev/null; then
  echo "Cần Homebrew: https://brew.sh"; exit 1
fi

echo "==> Cài ffmpeg, python 3.11"
brew list ffmpeg >/dev/null 2>&1 || brew install ffmpeg
brew list python@3.11 >/dev/null 2>&1 || brew install python@3.11
PY="$(brew --prefix python@3.11)/bin/python3.11"

echo "==> Tạo môi trường ảo .venv (Python 3.11)"
[ -d .venv ] || "$PY" -m venv .venv
source .venv/bin/activate
pip install -U pip wheel setuptools

echo "==> Cài thư viện lõi"
pip install -r requirements.txt

if [ "${SKIP_TTS:-0}" != "1" ]; then
  echo "==> Cài giọng đọc VieNeu-TTS (không cần torch, model tự tải ở lần chạy đầu)"
  pip install -r requirements-tts.txt
fi

[ -f .env ] || cp .env.example .env

echo "==> Kiểm tra encoder phần cứng"
ffmpeg -hide_banner -encoders 2>/dev/null | grep -q h264_videotoolbox \
  && echo "   h264_videotoolbox: có" || echo "   h264_videotoolbox: không có (sẽ dùng libx264)"

cat <<'MSG'

Xong! Tiếp theo:
  1. Mở file .env, điền GEMINI_API_KEY và CF_ACCOUNT_ID / CF_API_TOKEN
  2. source .venv/bin/activate
  3. Test nhanh không cần model:  python -m app.main "Vì sao bầu trời màu xanh" --tts macsay
  4. Nghe thử và chọn giọng:        python scripts/voice_test.py
  5. Chạy thật với VieNeu-TTS:      python -m app.main "Vì sao bầu trời màu xanh"
MSG
