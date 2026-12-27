# fb-video-ai

Nhập một chủ đề → ra video dọc 9:16 (Facebook Reels) có giọng đọc tiếng Việt, ảnh AI, hiệu ứng zoom, phụ đề, nhạc nền và caption kèm hashtag.

```
chủ đề ─► LLM viết kịch bản (Gemini / Groq / Ollama)
        ─► ảnh từng cảnh (Cloudflare FLUX / Pollinations)
        ─► giọng đọc viXTTS (chạy local trên Mac)
        ─► FFmpeg: zoom Ken Burns + phụ đề + nhạc nền ─► video.mp4 + caption.txt
```

## Cài đặt (Mac M1/M2/M3)

```bash
bash scripts/setup_mac.sh        # cài ffmpeg, Python 3.11, thư viện, tải model viXTTS (~1.9GB)
source .venv/bin/activate
nano .env                        # điền key (xem bên dưới)
python -m app.check              # kiểm tra key và provider
```

Chỉ muốn thử phần dựng video trước, chưa cài viXTTS: `SKIP_TTS=1 bash scripts/setup_mac.sh`, rồi chạy với `--tts macsay`.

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

- LLM và ảnh chạy qua API nên không tốn RAM máy, để dành RAM cho viXTTS (~3GB khi chạy).
- viXTTS chạy CPU: thời gian tạo giọng thường lâu hơn thời lượng audio vài lần. Hãy đo một video đầu để biết con số thực tế trên máy bạn.
- Dựng video dùng `h264_videotoolbox` (encoder phần cứng của Mac) nên nhanh và ít nóng máy.
- Chạy loạt 10-20 video: nên để chạy qua đêm bằng `--file topics.txt`.

## Cấu trúc

```
app/main.py        pipeline + CLI, có resume theo từng bước
app/llm.py         Gemini / Groq / Ollama, tự chuyển provider khi lỗi
app/prompts.py     prompt viết kịch bản (sửa ở đây để đổi giọng văn)
app/images.py      Cloudflare / Pollinations / ảnh dự phòng, chuẩn hoá khung 9:16
app/tts.py         viXTTS, macOS say, silent
app/textnorm.py    số -> chữ, viết tắt, tách câu cho viXTTS
app/subtitles.py   phụ đề .ass khớp theo thời gian thật của từng câu
app/video.py       lệnh FFmpeg
app/check.py       kiểm tra key và provider
```

## Xử lý lỗi thường gặp

- **`TTS` cài lỗi / không import được**: phải dùng Python 3.11 (`python --version` trong .venv). Thư viện TTS không hỗ trợ 3.12+.
- **Lỗi khi nạp checkpoint (`weights_only`, `GenerationMixin`)**: torch hoặc transformers bị nâng cấp. Chạy lại `pip install -r requirements-tts.txt`.
- **Giọng có tiếng lạ cuối câu**: viXTTS yếu với câu dưới 10 từ. Prompt đã yêu cầu câu dài, code cũng gộp câu ngắn; nếu vẫn bị, sửa `script.json` cho câu dài hơn rồi xoá file `audio/scene_XX.*` và `--resume`.
- **Chữ phụ đề lỗi dấu**: đổi `SUB_FONT` sang font có tiếng Việt, hoặc bỏ file .ttf vào `assets/fonts/` rồi đặt `SUB_FONT` đúng tên font.
- **Cloudflare báo hết quota**: tự chuyển sang Pollinations; quota reset lúc 7h sáng giờ Việt Nam (00:00 UTC).
- **Máy chậm/swap**: tắt bớt trình duyệt khi chạy viXTTS; không dùng Ollama cùng lúc.

## Lưu ý pháp lý khi đăng Facebook

- **viXTTS chỉ cho phép dùng phi thương mại** (Coqui Public Model License). Nếu trang bật kiếm tiền hoặc dùng cho kinh doanh, hãy đổi sang dịch vụ giọng đọc có giấy phép thương mại.
- Ảnh từ dịch vụ free: kiểm tra điều khoản sử dụng của từng nhà cung cấp nếu dùng cho mục đích thương mại.
- Gắn nhãn nội dung AI khi đăng nếu Facebook yêu cầu; đọc lại kịch bản trước khi đăng (`--review`) vì AI có thể viết sai sự thật.
- Chỉ dùng nhạc royalty-free và chỉ clone giọng của chính bạn hoặc người đã đồng ý.
