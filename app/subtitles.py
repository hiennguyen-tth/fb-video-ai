"""Tạo phụ đề .ass (chữ to, viền đen, đặt cao hơn thanh UI của Reels)."""
import config


def _ts(sec):
    cs = int(round(max(sec, 0) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _esc(text):
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def split_display(text, start, end, max_words):
    """Chia 1 câu dài thành nhiều dòng hiển thị ngắn, thời gian chia theo số ký tự."""
    words = text.split()
    groups, cur = [], []
    punct = (",", ".", "!", "?", ";", ":")
    for i, w in enumerate(words):  # ngắt theo cụm ý: ưu tiên ngắt ngay sau dấu câu
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if w.endswith(punct) and len(cur) >= 2:
            groups.append(cur)
            cur = []
        elif len(cur) >= max_words and not nxt.endswith(punct):  # từ kế tiếp kết thúc cụm thì gộp luôn
            groups.append(cur)
            cur = []
        elif len(cur) > max_words:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    if len(groups) > 1 and len(groups[-1]) <= 2:  # tránh dòng cuối lẻ loi 1-2 từ
        last = groups.pop()
        groups[-1] = groups[-1] + last
    total_chars = sum(len(" ".join(g)) for g in groups) or 1
    t, out = start, []
    for g in groups:
        line = " ".join(g)
        dur = (end - start) * len(line) / total_chars
        out.append((t, t + dur, line))
        t += dur
    return out


def _karaoke(text, dur):
    """Chia thời gian dòng cho từng từ theo độ dài -> chữ sáng dần theo giọng đọc."""
    words = text.split()
    total_cs = max(1, int(dur * 100 * 0.92))  # sáng hết trước khi dòng tắt một chút
    parts = [f"{{\\k{cs}}}{_esc(w)}" for w, cs in zip(words, karaoke_durations(words, total_cs))]
    return " ".join(parts)


def karaoke_durations(words, total_cs):
    """Chia total_cs (centi-giây) cho các từ theo trọng số len(w)+2.
    Dùng mốc tích luỹ b_i = round(total * W_i / W): d_i = b_i - b_(i-1) nên
    mọi d_i >= 0 (b không giảm) và tổng d_i = b_n - b_0 = total (tổng thu gọn)."""
    weights = [len(w) + 2 for w in words]
    wsum = sum(weights)
    out, acc, prev = [], 0, 0
    for wt in weights:
        acc += wt
        bound = (2 * total_cs * acc + wsum) // (2 * wsum)  # round(total*acc/wsum) bằng số nguyên
        out.append(bound - prev)
        prev = bound
    return out


def build_ass(events, path, title=None, title_end=0.0, keywords=None):
    """events: list (start, end, text) tính theo giây. keywords: list (start, end, text) nhãn in to đầu cảnh."""
    W, H = config.WIDTH, config.HEIGHT
    fs = config.SUB_FONT_SIZE
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {W}",
        f"PlayResY: {H}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        # karaoke: chữ trắng (Secondary) đổi sang vàng (Primary) khi được đọc tới
        f"Style: Sub,{config.SUB_FONT},{fs},{'&H0000E5FF' if config.SUB_KARAOKE else '&H00FFFFFF'},&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,7,2,2,90,90,{int(H * config.SUB_MARGIN_BOTTOM)},1",
        f"Style: Title,{config.SUB_FONT},{int(fs * 1.12)},&H0000E5FF,&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,8,3,8,90,90,{int(H * config.TITLE_MARGIN_TOP)},1",
        # nhãn từ khoá: chữ đen trên nền vàng (BorderStyle 3 = hộp nền), cùng vị trí với tiêu đề
        f"Style: Key,{config.SUB_FONT},{int(fs * 0.9)},&H00000000,&H00000000,&H0000E5FF,&H0000E5FF,"
        f"-1,0,0,0,100,100,0,0,3,14,0,8,90,90,{int(H * config.TITLE_MARGIN_TOP)},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if title and title_end > 0:
        lines.append(
            # không mờ dần lúc vào: khung hình ĐẦU TIÊN phải có sẵn chữ (đó là thứ người lướt thấy trước)
            f"Dialogue: 1,{_ts(0)},{_ts(title_end)},Title,,0,0,0,,{{\\fad(0,250)}}{_esc(title.upper())}"
        )
    pop = r"{\fad(60,180)\fscx70\fscy70\t(0,140,\fscx104\fscy104)\t(140,220,\fscx100\fscy100)}"
    for start, end, text in keywords or []:
        if text and end > start:
            lines.append(f"Dialogue: 1,{_ts(start)},{_ts(end)},Key,,0,0,0,,{pop}{_esc(text.upper())}")
    # hiệu ứng: hiện mờ nhanh + nảy từ 85% lên 100% kích thước
    anim = r"{\fad(70,0)\fscx85\fscy85\t(0,150,\fscx100\fscy100)}" if config.SUB_ANIM else ""
    for start, end, text in events:
        body = _karaoke(text, end - start) if config.SUB_KARAOKE else _esc(text)
        lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Sub,,0,0,0,,{anim}{body}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
