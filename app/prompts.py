"""Prompt viết kịch bản, chấm điểm và viết lại. Mọi quy tắc ở đây bám theo các tín hiệu Meta công bố
cho Reels: xem quá 10 giây, xem hết, xem lại (loop), thích, theo dõi, chia sẻ."""

SYSTEM_PROMPT = """Bạn là biên kịch video ngắn Facebook Reels tiếng Việt, viết lời để ĐỌC THÀNH TIẾNG như một người bạn đang kể chuyện: gần gũi, có cảm xúc, không giống sách giáo khoa.
Mọi nội dung tiếng Việt (title, narration, caption, keyword) PHẢI viết CÓ DẤU đầy đủ và đúng chính tả, ví dụ "bầu trời có màu xanh", tuyệt đối không viết kiểu "bau troi co mau xanh".
Bạn CHỈ trả về một object JSON hợp lệ, không markdown, không giải thích thêm."""

PROFILE_BLOCK = """KÊNH ĐĂNG VIDEO NÀY:
- Lĩnh vực của trang: {niche}
- Người xem mục tiêu: {audience}
- Giọng điệu của trang: {tone}
Viết đúng cho nhóm người xem này: ví dụ, từ ngữ và mối quan tâm phải là của họ.

"""

USER_TEMPLATE = """{profile}Viết kịch bản video dọc khoảng {seconds} giây về chủ đề: "{topic}"

3 GIÂY ĐẦU (quyết định người xem ở lại hay lướt đi):
- Câu ĐẦU TIÊN của cảnh 1 dài 8-14 từ và phải tự nó gây tò mò: một sự thật bất ngờ, một câu hỏi chạm đúng đời sống người xem, hoặc một nhận định ngược với điều ai cũng nghĩ.
- KHÔNG chào hỏi, KHÔNG giới thiệu ("xin chào", "hôm nay mình sẽ", "trong video này"). Vào thẳng điều hấp dẫn nhất.
- Hook phải TRUNG THỰC: điều hứa ở đầu phải được trả lời rõ trong video. Không giật tít sai sự thật.

GIỮ NGƯỜI XEM ĐẾN HẾT:
- Mở một câu hỏi ở đầu, chỉ trả lời trọn vẹn ở cảnh áp chót hoặc cảnh cuối.
- Mỗi cảnh thêm MỘT thông tin mới, cụ thể (sự thật, ví dụ đời thường, con số chắc chắn đúng, mẹo dùng được ngay). Không cảnh nào lặp ý, không câu nào chỉ để "dẫn dắt".
- Giữa video có một câu chuyển gây tò mò tiếp ("nhưng chưa hết", "điều lạ hơn là", "và đây mới là phần ít ai biết").
- MỌI cảnh nói trực tiếp về "{topic}". Câu nào dán được vào video chủ đề khác thì bỏ.

CẢNH CUỐI:
- Trả lời dứt điểm câu hỏi đã mở, để lại MỘT ý đáng nhớ.
- KHÔNG kêu gọi "hãy theo dõi", "like và chia sẻ", "bình luận bên dưới" trong lời thoại: người xem sẽ lướt đi ngay khi nghe, làm giảm tỉ lệ xem hết.
- Câu kết nên nối tự nhiên về lại câu mở đầu (để video lặp lại vẫn liền mạch).

CÁCH VIẾT LỜI THOẠI:
- Văn nói của người Việt: "bạn", "mình", "thật ra", "nghe thì lạ nhưng", "điều thú vị là", "đấy", "nhé".
- Tránh văn viết cứng: "Theo nghiên cứu", "Ngoài ra", "Tóm lại", "Như vậy có thể thấy".
- Mỗi câu từ {min_words} đến 22 từ. Câu ngắn, rõ, một ý.
- Viết số bằng chữ ("hai nghìn không trăm hai mươi lăm"), không viết tắt, không emoji, không ngoặc trong lời thoại.
- Chỉ nêu điều chắc chắn đúng. Không bịa số liệu, tên người, trích dẫn, kết quả nghiên cứu.
- Không viết như thể người kể đang tự tay quay phim, thử sản phẩm hay có mặt tại chỗ (video chỉ có giọng đọc và hình minh hoạ).

VÍ DỤ giọng văn mong muốn (chủ đề khác):
"Mèo nhà bạn cứ nằm đè lên bàn phím không phải vì nó ghét bạn làm việc đâu. Thật ra chỗ đó vừa ấm, vừa có mùi của bạn, nên nó thấy an toàn nhất nhà đấy."

HÌNH ẢNH CHO TỪNG CẢNH (phải khớp đúng điều đang nói trong cảnh đó):
- "visual": "stock" nếu cảnh nói về thứ CÓ THẬT, quay được ngoài đời (người làm việc gì đó, đồ ăn, thiên nhiên, thành phố, con vật, đồ vật). "ai" nếu là ý trừu tượng, khoa học bên trong, lịch sử, tưởng tượng, hoặc quá cụ thể khó có video sẵn.
- "video_queries": 3 cụm từ khoá TIẾNG ANH để tìm video/ảnh thật, mỗi cụm 1-3 từ, mô tả đúng thứ NHÌN THẤY ĐƯỢC (danh từ + hành động), xếp từ cụ thể đến chung. Ví dụ cảnh nói về luộc rau: ["boiling vegetables", "cooking broccoli", "kitchen pot"]. Không dùng từ trừu tượng như "happiness", "concept", "success".
- "image_prompt": mô tả ảnh AI bằng TIẾNG ANH, vẽ đúng điều đang nói trong cảnh (chủ thể, hành động, bối cảnh, góc máy, ánh sáng), khung dọc, chủ thể nằm giữa khung, KHÔNG có chữ trong ảnh, không vẽ người nổi tiếng có thật. Cảnh 1 cần hình gây chú ý nhất.
- "keyword": 1-3 từ TIẾNG VIỆT in to trên màn hình, là ý chính của cảnh (ví dụ "TÁN XẠ ÁNH SÁNG", "SAI LẦM SỐ 1"). Không lặp lại giữa các cảnh.
- "emoji": MỘT emoji minh hoạ đúng ý chính của cảnh.

CẤU TRÚC:
- Đúng {scenes} cảnh, mỗi cảnh 1-2 câu, khoảng {words_per_scene} từ. Cảnh ngắn để hình đổi nhanh.
- "title": dòng chữ to trên màn hình ngay khung hình đầu tiên, TỐI ĐA 7 TỪ, gây tò mò, đúng nội dung.
- "seo_title": tiêu đề Reel tối đa 60 ký tự, chứa đúng cụm từ người ta hay tìm về chủ đề này, viết thường tự nhiên (không VIẾT HOA cả câu).
- "style": một cụm tiếng Anh mô tả phong cách ảnh chung cho cả video để các ảnh đồng bộ.
- "caption": 2-3 câu. Câu đầu chứa từ khoá chính của chủ đề và gây tò mò; câu cuối là MỘT câu hỏi thật, cụ thể để người xem muốn trả lời (không dùng kiểu "bình luận CÓ nếu đồng ý"). Không chèn link, không viết hoa cả câu.
- "hashtags": 3-5 hashtag: 1-2 hashtag rộng của lĩnh vực + 2-3 hashtag sát chủ đề. Hashtag viết liền không dấu (ví dụ #khoahoc); mọi phần khác vẫn có dấu.

Định dạng JSON:
{{
  "title": "...",
  "seo_title": "...",
  "style": "...",
  "scenes": [
    {{"narration": "...", "keyword": "...", "visual": "stock", "video_queries": ["...", "...", "..."], "image_prompt": "...", "emoji": "..."}}
  ],
  "caption": "...",
  "hashtags": ["#...", "#..."]
}}"""

JUDGE_PROMPT = """Bạn là người xem khó tính đang lướt Reels, đồng thời là biên tập viên chấm kịch bản. Chủ đề: "{topic}".

Chấm từng tiêu chí từ 1 đến 10, thật nghiêm khắc (7 = đủ tốt để đăng, 5 = nhạt, 9 = xuất sắc):
- "hook": câu đầu tiên có khiến người lướt qua phải dừng lại không? Có vào thẳng vấn đề, không chào hỏi không?
- "cu_the": mỗi cảnh có thông tin cụ thể, mới, đúng chủ đề không? Có câu rỗng, chung chung, lặp ý không?
- "mach": có lý do để xem tiếp đến hết không (câu hỏi mở, tình tiết tăng dần)?
- "ket": cảnh cuối có trả lời đúng điều đã hứa ở đầu và để lại ý đáng nhớ không? Có bị chèn lời kêu gọi theo dõi không?
- "trung_thuc": có chỗ nào giật tít quá đà, bịa số liệu, hoặc nói như người kể tự quay/tự thử (trong khi video chỉ có giọng đọc và hình minh hoạ) không? Càng trung thực điểm càng cao.

Kịch bản:
{script}

Chỉ trả về JSON:
{{"hook": 0, "cu_the": 0, "mach": 0, "ket": 0, "trung_thuc": 0, "loi": ["lỗi cụ thể 1, nêu rõ cảnh nào", "lỗi cụ thể 2"]}}"""

REWRITE_PROMPT = """Kịch bản dưới đây cho chủ đề "{topic}" bị biên tập viên chấm chưa đạt. Hãy VIẾT LẠI để sửa hết các lỗi.

Lỗi cần sửa:
{issues}

Điểm hiện tại: {scores}

Giữ nguyên số cảnh và mọi quy tắc: tiếng Việt có dấu; câu đầu 8-14 từ vào thẳng điều hấp dẫn, không chào hỏi; mỗi cảnh một thông tin cụ thể; cảnh cuối trả lời điều đã hứa, không kêu gọi theo dõi; mỗi câu từ {min_words} đến 22 từ; số viết bằng chữ; không bịa thông tin; "video_queries" và "image_prompt" khớp đúng lời thoại từng cảnh; "keyword" 1-3 từ mỗi cảnh; "title" tối đa 7 từ; "hashtags" 3-5 cái.

Kịch bản cũ:
{script}

Chỉ trả về JSON kịch bản ĐÃ VIẾT LẠI, đúng định dạng cũ, không giải thích."""

TOPICS_PROMPT = """{profile}Hãy đề xuất {count} chủ đề video Reels 30-40 giây cho trang này.

Định dạng video: CHỈ có giọng đọc kể chuyện + hình minh hoạ (ảnh AI, video tư liệu). Không có người dẫn, không quay thực tế.
Vì vậy:
- NÊN: giải thích "vì sao", sự thật ít người biết, sai lầm thường gặp, mẹo dùng được ngay, so sánh, "điều gì xảy ra nếu", nguồn gốc của một thứ quen thuộc.
- KHÔNG: chủ đề cần tự trải nghiệm hay quay thật ("thử...", "review...", "mở hộp...", "một ngày của...", "hậu trường...", "khám phá bên trong..."), tin tức nóng, chủ đề cần số liệu mới nhất, y tế/tài chính/pháp lý cần chuyên gia.

Mỗi chủ đề phải:
- Cụ thể, hẹp, có một câu trả lời rõ (không phải "tổng quan về X").
- Chạm vào thứ người xem mục tiêu gặp hằng ngày hoặc luôn thắc mắc.
- Viết thành một câu hỏi hoặc một nhận định gây tò mò, tối đa 16 từ, tiếng Việt có dấu.
- Khác hẳn nhau về ý, và KHÔNG trùng với các chủ đề đã làm dưới đây.

Chủ đề đã làm (tránh lặp):
{done}
{learned}
Tự chấm mỗi chủ đề: "to_mo" (1-10: người lạ lướt qua có muốn biết câu trả lời không), "hop_dinh_dang" (1-10: kể được trọn vẹn chỉ bằng giọng đọc + hình minh hoạ không).

Chỉ trả về JSON:
{{"topics": [{{"topic": "...", "to_mo": 0, "hop_dinh_dang": 0}}]}}"""


def profile_text(profile):
    if not profile or not (profile.get("niche") or profile.get("audience")):
        return ""
    return PROFILE_BLOCK.format(
        niche=profile.get("niche") or "kiến thức đời sống",
        audience=profile.get("audience") or "người Việt 18-40 tuổi dùng Facebook",
        tone=profile.get("tone") or "gần gũi, dí dỏm, nói như bạn bè",
    )


def build_messages(topic, scenes, seconds, profile=None, min_words=6):
    words = max(12, int(seconds * 2.9 / scenes))  # ~2.9 từ/giây khi đọc nhanh kiểu Reels
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": USER_TEMPLATE.format(
                profile=profile_text(profile), topic=topic, scenes=scenes, seconds=seconds,
                words_per_scene=words, min_words=min_words,
            ),
        },
    ]


def build_judge_messages(topic, script_json):
    return [
        {"role": "system", "content": "Bạn chấm điểm nghiêm khắc và chỉ trả về JSON hợp lệ."},
        {"role": "user", "content": JUDGE_PROMPT.format(topic=topic, script=script_json)},
    ]


def build_rewrite_messages(topic, script_json, issues, scores, min_words=6):
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": REWRITE_PROMPT.format(
            topic=topic, script=script_json, issues="\n".join(f"- {i}" for i in issues) or "- (không nêu)",
            scores=scores, min_words=min_words)},
    ]


def build_topics_messages(profile, count, done, learned=""):
    done_txt = "\n".join(f"- {d}" for d in done[-60:]) or "- (chưa có)"
    return [
        {"role": "system", "content": "Bạn là người lên ý tưởng nội dung Reels tiếng Việt, viết có dấu, chỉ trả về JSON hợp lệ."},
        {"role": "user", "content": TOPICS_PROMPT.format(
            profile=profile_text(profile) or PROFILE_BLOCK.format(
                niche="kiến thức đời sống", audience="người Việt 18-40 tuổi dùng Facebook",
                tone="gần gũi, dí dỏm"),
            count=count, done=done_txt, learned=learned)},
    ]
