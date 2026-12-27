# fb-video-ai

Nhập một chủ đề → ra video dọc 9:16 cho Facebook Reels (giọng đọc tiếng Việt, hình minh hoạ, phụ đề, nhạc nền) → hẹn giờ đăng lên fanpage.

```
chủ đề ─► AI viết kịch bản ─► AI chấm điểm, chưa đạt thì viết lại hoặc bỏ
        ─► hình từng cảnh (video thật Pixabay / ảnh AI), có kiểm tra khớp lời thoại
        ─► giọng đọc VieNeu-TTS (chạy trên máy)
        ─► dựng hình: đổi góc máy ~3 giây/lần, tiêu đề, nhãn từ khoá, phụ đề karaoke
        ─► hẹn giờ đăng lên fanpage ─► lấy số liệu thật ─► gợi ý chủ đề tiếp theo
```

## Cài đặt (Mac M1/M2/M3)

```bash
bash scripts/setup_mac.sh        # ffmpeg, Python 3.11, thư viện, VieNeu-TTS
source .venv/bin/activate
nano .env                        # điền key
python -m app.check              # kiểm tra key và provider
python scripts/voice_test.py     # nghe thử giọng, chọn rồi đặt VOICE=... trong .env
```

Đang dùng bản cũ: chạy `python scripts/upgrade_env.py --apply` để đưa `.env` về cấu hình mới (không đụng tới key, token).

| Dịch vụ | Dùng cho | Lấy key |
|---|---|---|
| Gemini | viết + chấm kịch bản, kiểm tra hình | aistudio.google.com/apikey |
| Cloudflare Workers AI | ảnh AI | dash.cloudflare.com → AI → Workers AI |
| Pixabay | video và ảnh thật | pixabay.com/api/docs |
| Groq, Ollama, Pollinations | dự phòng | tuỳ chọn |

## Quy trình hằng tuần

```bash
python -m app.audit                               # 1. rà cấu hình theo các yếu tố ảnh hưởng lượt xem
python -m app.topics --page panda -n 20 --append  # 2. gợi ý chủ đề hợp trang, ghi vào topics.txt
python -m app.main --file topics.txt --post       # 3. làm video và hẹn giờ đăng
python -m app.post --queue                        # 4. xem hàng chờ và lịch đã hẹn
python -m app.stats                               # 5. sau vài ngày: xem video nào giữ chân người xem
```

Bước 5 lưu `output/stats.json`; lần chạy bước 2 kế tiếp sẽ dựa vào video nhiều và ít người xem nhất của chính trang đó.

Các lệnh khác:

```bash
python -m app.main "Vì sao bầu trời có màu xanh" --review   # dừng lại cho bạn sửa kịch bản
python -m app.main --resume output/<thư-mục>                # làm tiếp / dựng lại
python -m app.post --auto                                   # đăng tiếp hàng chờ (chạy nền: scripts/autocomment.sh install)
python -m app.clean                                         # dọn ổ đĩa
python -m pytest tests -q                                   # chạy bộ kiểm thử (pip install -r requirements-dev.txt)
```

Các bất biến của phần logic (lịch đăng, khớp hình-tiếng, phụ đề, chống đăng trùng...) được phát biểu và chứng minh trong [CHUNG-MINH.md](CHUNG-MINH.md).

## Cấu hình trang (`pages.json`)

Xem mẫu trong `pages.example.json`. Ba dòng quan trọng nhất với lượt xem:

```json
"niche": "mẹo nấu ăn nhanh, sai lầm thường gặp trong bếp và cách sửa",
"audience": "người đi làm bận rộn 22-45 tuổi tự nấu cơm nhà",
"post_times": ["11:45", "19:30", "21:15"]
```

`niche` và `audience` được đưa vào prompt viết kịch bản và gợi ý chủ đề. Mỗi trang nên giữ một lĩnh vực.

## Phần mềm này làm gì để video có người xem

Căn cứ là những gì Meta công bố về cách xếp hạng Reels: dự đoán người xem có xem quá 10 giây, xem hết, xem lại, thích, theo dõi và chia sẻ hay không; lượt xem dưới 3 giây là tín hiệu xấu.

| Vấn đề | Cách xử lý trong code |
|---|---|
| Người xem lướt đi trong 3 giây đầu | Câu mở 8-14 từ vào thẳng điều gây tò mò, cấm chào hỏi. Tiêu đề có sẵn ngay khung hình đầu tiên. AI chấm riêng điểm hook, hook yếu thì viết lại. |
| Xem dở rồi bỏ | Video ~32 giây, 6 cảnh ngắn, mỗi cảnh một thông tin mới, câu hỏi mở ở đầu chỉ trả lời ở cuối. Không có lời kêu gọi "hãy theo dõi" trong lời thoại. |
| Hình đứng yên | Ảnh tĩnh được cắt sang góc máy khác mỗi ~3 giây (toàn cảnh ↔ cận cảnh). Xen video thật khi cảnh nói về thứ quay được ngoài đời. |
| Hình không khớp lời | Gemini chấm từng clip/ảnh lấy từ kho, lạc đề thì loại. |
| Chữ bị giao diện Reels che | Phụ đề 3-4 từ, đặt trên vùng 35% đáy; tiêu đề dưới vùng 14% đỉnh. |
| Kịch bản nhạt vẫn được đăng | Cổng chất lượng: dưới 7/10 thì viết lại theo đúng lỗi, vẫn dưới 5.5 thì bỏ chủ đề. |
| Chủ đề hứa điều video không làm được | Cảnh báo và lọc các chủ đề kiểu "thử...", "review...", "hậu trường..." (cần quay thật). |
| Caption kém | Câu đầu chứa từ khoá, kết bằng một câu hỏi thật, tối đa 5 hashtag, cảnh báo khi có link (Meta: caption không link, ít chữ hoa, không quá 5 hashtag hoạt động tốt nhất). |
| Đăng dày, sai giờ | Mặc định 3 bài/ngày, giờ đăng cố định theo `post_times`, hẹn giờ ngay trên Facebook. |
| Không biết cái gì hiệu quả | `app.stats` lấy lượt xem, thời gian xem trung bình, % xem của từng reel và giờ đăng tốt nhất. |

Khi đăng, video được gửi kèm tiêu đề Reel (`seo_title`) và cờ `is_ai_generated` để Facebook gắn nhãn nội dung AI.

### Giới hạn cần biết

- Không công cụ nào bảo đảm được lượt xem. Phần mềm chỉ loại bỏ những lý do rõ ràng khiến video bị lướt qua; chủ đề và độ đều đặn của trang vẫn quyết định phần lớn.
- Meta giảm phân phối và có thể tắt kiếm tiền với nội dung không nguyên bản hoặc sản xuất hàng loạt theo khuôn. Nên dùng `--review` để thêm góc nhìn riêng, đặc biệt trong vài tuần đầu.
- Không dùng công cụ này để tăng tương tác giả (bình luận tự động, đăng cùng một video lên nhiều trang). Các cách đó làm trang bị hạn chế.
- AI có thể viết sai sự thật. Đọc lại kịch bản với chủ đề quan trọng.

## Cấu trúc

```
app/main.py        pipeline + CLI
app/prompts.py     prompt viết, chấm, viết lại kịch bản và gợi ý chủ đề
app/llm.py         gọi Gemini / Groq / Ollama, cổng chất lượng kịch bản
app/topics.py      gợi ý chủ đề theo trang, lọc trùng và lọc chủ đề sai định dạng
app/images.py      ảnh AI (Cloudflare, Pollinations), ảnh thật (Pixabay)
app/stock.py       video thật từ Pixabay
app/vision.py      chấm hình có khớp lời thoại
app/tts.py         VieNeu-TTS, macOS say, silent
app/motion.py      dựng hình: cú máy, chuyển cảnh, emoji, thanh tiến độ
app/subtitles.py   phụ đề karaoke, tiêu đề, nhãn từ khoá
app/facebook.py    đăng Reels, hẹn giờ, hàng chờ, lịch sử
app/stats.py       số liệu Reels đã đăng
app/audit.py       rà soát cấu hình
app/clean.py       dọn ổ đĩa
tests/             bộ kiểm thử (pytest)
```

## Xử lý lỗi thường gặp

- **`vieneu` không import được**: `pip install -r requirements-tts.txt` trong .venv (Python 3.10+).
- **Nhiều chủ đề bị "loại vì kịch bản yếu"**: chủ đề quá chung hoặc sai định dạng. Dùng `python -m app.topics`, hoặc hạ `SCRIPT_REJECT_SCORE`.
- **`app.stats` báo thiếu quyền**: tạo token mới có `read_insights` rồi chạy lại `scripts/fb_token.py`.
- **Facebook không nhận tiêu đề / nhãn AI / ảnh bìa**: code tự bỏ tham số bị từ chối và đăng tiếp; tắt hẳn bằng `FB_SEND_TITLE`, `FB_AI_LABEL`, `FB_UPLOAD_COVER`.
- **Người khác thấy "thước phim không tồn tại"**: app Facebook còn ở chế độ Development, cần chuyển sang Live.
- **Chữ phụ đề lỗi dấu**: đổi `SUB_FONT` sang font có tiếng Việt, hoặc bỏ file .ttf vào `assets/fonts/`.
- **Hết dung lượng**: `python -m app.clean`.

## Lưu ý pháp lý

- VieNeu-TTS dùng giấy phép Apache 2.0. Chỉ nhân bản giọng của chính bạn hoặc người đã đồng ý.
- Video Pixabay theo Pixabay License. Ảnh AI: xem điều khoản của từng nhà cung cấp nếu dùng thương mại.
- Chỉ dùng nhạc không bản quyền.
