# fb-video-ai

Nhập một chủ đề → ra video dọc 9:16 (Facebook Reels) có giọng đọc tiếng Việt, ảnh AI, hiệu ứng zoom, phụ đề, nhạc nền và caption kèm hashtag.

```
chủ đề ─► LLM viết kịch bản (Gemini / Groq / Ollama)
        ─► ảnh từng cảnh (Cloudflare FLUX / Pollinations)
        ─► giọng đọc VieNeu-TTS (chạy local trên Mac, CPU)
        ─► FFmpeg: zoom Ken Burns + phụ đề + nhạc nền ─► video.mp4 + caption.txt
```

## Cài đặt (Mac M1/M2/M3)

```bash
bash scripts/setup_mac.sh        # cài ffmpeg, Python 3.11, thư viện, VieNeu-TTS
source .venv/bin/activate
nano .env                        # điền key (xem bên dưới)
python -m app.check              # kiểm tra key và provider
python scripts/voice_test.py     # nghe thử các giọng, chọn rồi đặt VOICE=... trong .env
```

Chỉ muốn thử phần dựng video trước, chưa cài giọng đọc: `SKIP_TTS=1 bash scripts/setup_mac.sh`, rồi chạy với `--tts macsay`.

### Lấy key miễn phí

| Dịch vụ | Dùng cho | Lấy ở đâu |
|---|---|---|
| Gemini | viết kịch bản (chính) | aistudio.google.com/apikey |
| Groq | viết kịch bản (dự phòng) | console.groq.com/keys |
| Cloudflare Workers AI | ảnh FLUX (chính) | dash.cloudflare.com → AI → Workers AI → Use REST API |
| Pollinations | ảnh (dự phòng) | enter.pollinations.ai (không key vẫn chạy, nhưng chậm hơn) |

Không bắt buộc điền hết: provider nào thiếu key sẽ tự bỏ qua và chuyển sang cái tiếp theo.

## Sử dụng

```bash
# 1 video
python -m app.main "Vì sao bầu trời có màu xanh"

# cả loạt (mỗi dòng một chủ đề), model giọng chỉ nạp 1 lần
python -m app.main --file topics.txt

# dừng lại cho bạn sửa kịch bản trước khi làm ảnh/giọng (khuyên dùng)
python -m app.main "Lịch sử bánh mì Việt Nam" --review

# chạy tiếp / dựng lại thư mục cũ (ảnh, giọng đã làm sẽ được giữ)
python -m app.main --resume output/2026-11-14_0930_lich-su-banh-mi-viet-nam

# tuỳ chỉnh
python -m app.main "Chủ đề" --scenes 5 --seconds 45 --tts macsay
```

Kết quả nằm trong `output/<ngày>_<chủ-đề>/`:

- `<tieu-de>.mp4`: video để đăng
- `caption.txt`: caption + hashtag
- `script.json`: kịch bản (sửa rồi `--resume` để làm lại)
- `images/`, `audio/`: muốn đổi ảnh/giọng cảnh nào thì xoá file cảnh đó rồi `--resume`

## Hiệu năng trên M1 8GB

- LLM và ảnh chạy qua API nên không tốn RAM máy, để dành RAM cho giọng đọc.
- VieNeu-TTS chạy CPU qua ONNX, không cần torch hay GPU. Lần chạy đầu tự tải model về cache Hugging Face.
- Máy chậm thì thử `TTS_PRECISION=int8` (nhanh hơn, nghe lại xem có méo không) hoặc `TTS_MODEL=v3nano` (nhẹ nhất, chất lượng thấp hơn).
- Dựng video dùng `h264_videotoolbox` (encoder phần cứng của Mac) nên nhanh và ít nóng máy.
- Chạy loạt 10-20 video: nên để chạy qua đêm bằng `--file topics.txt`.

## Cấu trúc

```
app/main.py        pipeline + CLI, có resume theo từng bước
app/llm.py         Gemini / Groq / Ollama, tự chuyển provider khi lỗi
app/prompts.py     prompt viết kịch bản (sửa ở đây để đổi giọng văn)
app/images.py      Cloudflare / Pollinations / ảnh dự phòng, chuẩn hoá khung 9:16
app/tts.py         VieNeu-TTS, macOS say, silent
app/textnorm.py    số -> chữ, viết tắt, tách câu cho giọng đọc
app/subtitles.py   phụ đề .ass khớp theo thời gian thật của từng câu
app/video.py       lệnh FFmpeg
app/check.py       kiểm tra key và provider
```

## Xử lý lỗi thường gặp

- **`vieneu` không import được**: chạy lại `pip install -r requirements-tts.txt` trong .venv (cần Python 3.10 trở lên).
- **Báo không có giọng**: tên trong `VOICE` phải đúng như danh sách in ra khi chạy `python scripts/voice_test.py`.
- **Giọng đọc vấp / thừa tiếng ở câu ngắn**: sửa `script.json` cho câu dài hơn rồi xoá file `audio/scene_XX.*` và `--resume`; hoặc hạ `VOICE_TEMPERATURE` xuống 0.6.
- **Chữ phụ đề lỗi dấu**: đổi `SUB_FONT` sang font có tiếng Việt, hoặc bỏ file .ttf vào `assets/fonts/` rồi đặt `SUB_FONT` đúng tên font.
- **Cloudflare báo hết quota**: tự chuyển sang Pollinations; quota reset lúc 7h sáng giờ Việt Nam (00:00 UTC).
- **Máy chậm/swap**: tắt bớt trình duyệt khi tạo giọng; không dùng Ollama cùng lúc.

## Lưu ý pháp lý khi đăng Facebook

- VieNeu-TTS dùng giấy phép Apache 2.0. Âm thanh tạo ra có thể được VieNeu gắn watermark để nhận diện là giọng AI.
- Ảnh từ dịch vụ free: kiểm tra điều khoản sử dụng của từng nhà cung cấp nếu dùng cho mục đích thương mại.
- Gắn nhãn nội dung AI khi đăng nếu Facebook yêu cầu; đọc lại kịch bản trước khi đăng (`--review`) vì AI có thể viết sai sự thật.
- Chỉ dùng nhạc royalty-free và chỉ clone giọng của chính bạn hoặc người đã đồng ý.
