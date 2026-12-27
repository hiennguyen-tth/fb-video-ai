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
    for w in words:  # ưu tiên ngắt dòng sau dấu phẩy
        cur.append(w)
        if len(cur) >= max_words or (w.endswith(",") and len(cur) >= 3):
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
    weights = [len(w) + 2 for w in words]
    wsum = sum(weights)
    parts, used = [], 0
    for i, (w, wt) in enumerate(zip(words, weights)):
        cs = total_cs - used if i == len(words) - 1 else max(1, round(total_cs * wt / wsum))
        used += cs
        parts.append(f"{{\\k{cs}}}{_esc(w)}")
    return " ".join(parts)


def build_ass(events, path, title=None, title_end=0.0):
    """events: list (start, end, text) tính theo giây."""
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
        f"-1,0,0,0,100,100,0,0,1,6,2,2,80,80,{int(H * 0.2)},1",
        f"Style: Title,{config.SUB_FONT},{int(fs * 1.05)},&H0000E5FF,&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,7,3,8,70,70,{int(H * 0.11)},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if title and title_end > 0:
        lines.append(
            f"Dialogue: 1,{_ts(0)},{_ts(title_end)},Title,,0,0,0,,{{\\fad(200,300)}}{_esc(title.upper())}"
        )
    # hiệu ứng: hiện mờ nhanh + nảy từ 85% lên 100% kích thước
    anim = r"{\fad(70,0)\fscx85\fscy85\t(0,150,\fscx100\fscy100)}" if config.SUB_ANIM else ""
    for start, end, text in events:
        body = _karaoke(text, end - start) if config.SUB_KARAOKE else _esc(text)
        lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Sub,,0,0,0,,{anim}{body}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
