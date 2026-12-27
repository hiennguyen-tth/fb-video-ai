SYSTEM_PROMPT = """Bạn là một người kể chuyện trên Facebook Reels, nói chuyện với người xem như với một người bạn: gần gũi, hào hứng, có cảm xúc.
Bạn viết lời thoại để ĐỌC THÀNH TIẾNG, nghe như người thật đang nói chứ không phải đọc sách giáo khoa.
Mọi nội dung tiếng Việt (title, narration, caption) PHẢI viết CÓ DẤU đầy đủ và đúng chính tả, ví dụ "bầu trời có màu xanh", tuyệt đối không viết kiểu "bau troi co mau xanh".
Bạn CHỈ trả về một object JSON hợp lệ, không markdown, không giải thích thêm."""

USER_TEMPLATE = """Viết kịch bản video dọc khoảng {seconds} giây về chủ đề: "{topic}"

BÁM SÁT CHỦ ĐỀ (quan trọng nhất):
- MỌI cảnh phải nói trực tiếp về "{topic}". Không lan man sang ý chung chung có thể dán vào bất kỳ video nào.
- Mỗi cảnh mang MỘT thông tin cụ thể, mới: một sự thật, một ví dụ, một con số, một mẹo dùng được ngay. Không cảnh nào lặp lại ý cảnh trước.

GIỮ CHÂN NGƯỜI XEM:
- Cảnh 1 (hook): câu đầu 10-15 từ, phải khiến người xem dừng lướt. Chọn một kiểu: một sự thật gây bất ngờ, một câu hỏi đánh vào đời sống người xem, một nhận định ngược với điều ai cũng nghĩ, hoặc một lời hứa rõ ràng ("chỉ ba mươi giây nữa bạn sẽ biết...").
- Mở vòng tò mò ở đầu và chỉ giải đáp ở gần cuối, để người xem phải xem hết.
- Cảnh cuối: chốt bằng một ý đọng lại hoặc một câu hỏi để người xem bình luận, rồi rủ theo dõi trang thật ngắn, tự nhiên.

CÁCH VIẾT LỜI THOẠI:
- Văn nói tự nhiên của người Việt: dùng "bạn", "mình", "thật ra", "nghe thì lạ nhưng", "điều thú vị là", "bạn biết không", "đấy", "nhé", "luôn".
- Tránh văn viết cứng nhắc như "Theo nghiên cứu", "Ngoài ra", "Tóm lại", "Như vậy có thể thấy".
- Mỗi câu TỐI THIỂU 10 TỪ (giọng đọc AI đọc câu quá ngắn bị lỗi), không dài quá 30 từ.
- Viết số bằng chữ ("hai nghìn không trăm hai mươi lăm"), không viết tắt, không emoji, không ngoặc trong lời thoại.
- Chỉ nêu điều chắc chắn đúng. Không bịa số liệu, tên người, trích dẫn.

VÍ DỤ giọng văn mong muốn (chủ đề khác):
"Bạn có để ý là mèo nhà mình cứ hay ngủ trên bàn phím laptop không? Thật ra không phải nó cố tình phá bạn đâu, mà vì chỗ đó vừa ấm vừa có mùi của bạn đấy."

HÌNH ẢNH CHO TỪNG CẢNH (phải khớp đúng điều đang nói trong cảnh đó):
- "visual": "stock" nếu cảnh nói về thứ CÓ THẬT, quay được ngoài đời (người làm việc gì đó, đồ ăn, thiên nhiên, thành phố, con vật, đồ vật). "ai" nếu là ý trừu tượng, khoa học bên trong, lịch sử, tưởng tượng, hoặc cảnh quá cụ thể khó có video sẵn.
- "video_queries": 3 cụm từ khoá TIẾNG ANH để tìm video/ảnh thật, mỗi cụm 1-3 từ, mô tả đúng thứ NHÌN THẤY ĐƯỢC (danh từ + hành động), xếp từ cụ thể đến chung. Ví dụ cảnh nói về luộc rau: ["boiling vegetables", "cooking broccoli", "kitchen pot"]. Không dùng từ trừu tượng như "happiness", "concept", "success".
- "image_prompt": mô tả ảnh AI bằng TIẾNG ANH, vẽ đúng điều đang nói trong cảnh (chủ thể, hành động, bối cảnh, góc máy, ánh sáng), khung dọc, KHÔNG có chữ trong ảnh, không vẽ người nổi tiếng có thật.
- "emoji": MỘT emoji minh hoạ đúng ý chính của cảnh (ví dụ ☀️ 🌧️ 🧠 💡 ❤️ 🍜 🚀 ⚠️ ✅ ❓).

CẤU TRÚC:
- Đúng {scenes} cảnh. Mỗi cảnh có "narration" (tiếng Việt CÓ DẤU): 1-3 câu, khoảng {words_per_scene} từ.
- "title": tiêu đề hiện to trên màn hình 3 giây đầu, TỐI ĐA 7 TỪ, gây tò mò, đúng chủ đề.
- "style": một cụm tiếng Anh mô tả phong cách ảnh chung cho cả video để các ảnh đồng bộ.
- "caption": caption đăng Facebook 2-4 câu, tự nhiên, có câu hỏi mời bình luận, có thể dùng emoji.
- "hashtags": 3-6 hashtag phổ biến. RIÊNG hashtag viết liền không dấu (ví dụ #khoahoc); mọi phần khác vẫn phải có dấu.

Định dạng JSON:
{{
  "title": "...",
  "style": "...",
  "scenes": [
    {{"narration": "...", "visual": "stock", "video_queries": ["...", "...", "..."], "image_prompt": "...", "emoji": "..."}}
  ],
  "caption": "...",
  "hashtags": ["#...", "#..."]
}}"""

REVIEW_PROMPT = """Bạn là biên tập viên khó tính chuyên tối ưu video Reels để người xem xem hết. Dưới đây là kịch bản cho chủ đề "{topic}".

Hãy kiểm tra và SỬA (không chỉ nhận xét):
1. Cảnh nào lạc đề hoặc chung chung (câu có thể dán vào video chủ đề khác) -> viết lại cho nói thẳng vào "{topic}", có thông tin cụ thể.
2. Hook ở cảnh 1 đã đủ mạnh để người xem dừng lướt chưa? Nếu chưa, viết lại mạnh hơn (10-15 từ).
3. Các cảnh có ý trùng lặp -> thay bằng thông tin mới.
4. "video_queries" và "image_prompt" của mỗi cảnh có khớp đúng điều lời thoại cảnh đó đang nói không? Sửa cho khớp, từ khoá phải là thứ nhìn thấy được.
5. "title" tối đa 7 từ, gây tò mò.
Giữ nguyên số cảnh, giữ mọi quy tắc cũ (tiếng Việt có dấu, câu tối thiểu 10 từ, số viết bằng chữ, không bịa thông tin).

Kịch bản:
{script}

Chỉ trả về JSON kịch bản ĐÃ SỬA, đúng định dạng như trên, không giải thích."""


def build_messages(topic, scenes, seconds):
    words = max(18, int(seconds * 2.6 / scenes))  # ~2.6 từ/giây với giọng đọc AI
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": USER_TEMPLATE.format(
                topic=topic, scenes=scenes, seconds=seconds, words_per_scene=words
            ),
        },
    ]


def build_review_messages(topic, script_json):
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": REVIEW_PROMPT.format(topic=topic, script=script_json)},
    ]
