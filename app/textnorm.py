"""Chuẩn hoá văn bản tiếng Việt trước khi đưa vào TTS (số -> chữ, viết tắt...)."""
import re

import config

DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
GROUPS = ["", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ"]

ABBREV = {
    r"\bTP\.?\s?HCM\b": "Thành phố Hồ Chí Minh",
    r"\bTP\.": "thành phố",
    r"\bVN\b": "Việt Nam",
    r"\bA\.?I\b": "Ây Ai",
    r"\bUSD\b": "đô la Mỹ",
    r"\bkm\b": "ki lô mét",
    r"\bkg\b": "ki lô gam",
    r"&": " và ",
    r"%": " phần trăm",
    r"\+": " cộng ",
}


def _read_three(n, full):
    """Đọc số 0-999. full=True: đọc đủ 'không trăm' khi có nhóm lớn hơn phía trước."""
    tram, chuc, dv = n // 100, (n // 10) % 10, n % 10
    out = []
    if tram or full:
        out += [DIGITS[tram], "trăm"]
    if chuc == 0:
        if dv and (tram or full):
            out.append("linh")
    elif chuc == 1:
        out.append("mười")
    else:
        out += [DIGITS[chuc], "mươi"]
    if dv:
        if dv == 1 and chuc >= 2:
            out.append("mốt")
        elif dv == 5 and chuc >= 1:
            out.append("lăm")
        else:
            out.append(DIGITS[dv])
    return " ".join(out)


MAX_DIGITS = 3 * len(GROUPS)  # read_int đọc được tới 10^18 - 1


def read_int(n):
    n = int(n)
    if abs(n) >= 10 ** MAX_DIGITS:
        return " ".join(DIGITS[int(c)] for c in str(abs(n)))
    if n == 0:
        return "không"
    if n < 0:
        return "âm " + read_int(-n)
    groups = []
    while n:
        groups.append(n % 1000)
        n //= 1000
    parts = []
    for i in range(len(groups) - 1, -1, -1):
        g = groups[i]
        if g == 0:
            continue
        has_higher = i < len(groups) - 1
        parts.append(_read_three(g, has_higher))
        if GROUPS[i]:
            parts.append(GROUPS[i])
    return " ".join(parts)


def _num_repl(m):
    s = m.group(0)
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):  # 1.000.000 kiểu Việt
        return read_int(s.replace(".", ""))
    if re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}", s):  # 1,000,000 kiểu Anh (từ 2 dấu)
        return read_int(s.replace(",", ""))
    if re.fullmatch(r"\d+[,.]\d+", s):  # số thập phân 3,5 / 3.5
        a, b = re.split(r"[,.]", s)
        dec = " ".join(DIGITS[int(c)] for c in b) if b.startswith("0") else read_int(b)
        return f"{read_int(a)} phẩy {dec}"
    if len(s) > MAX_DIGITS or (len(s) > 1 and s.startswith("0")):  # số điện thoại, mã số, số quá lớn
        return " ".join(DIGITS[int(c)] for c in s)
    return read_int(s)


def builtin_normalize(text):
    for pat, rep in ABBREV.items():
        text = re.sub(pat, rep, text)
    text = re.sub(r"(\d{1,2})/(\d{1,2})/(\d{4})", r"ngày \1 tháng \2 năm \3", text)
    text = re.sub(r"\d+(?:[.,]\d+)*", _num_repl, text)
    text = re.sub(r"[\"“”‘’'()\[\]{}*#_~|<>]", "", text)
    text = re.sub(r"\s*[-–—]\s*", ", ", text)
    text = re.sub(r"\s+([,.!?])", r"\1", text)
    text = re.sub(r"\.{2,}", ".", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize(text):
    if config.NORMALIZER == "vinorm":
        try:
            from vinorm import TTSnorm

            text = TTSnorm(text, unknown=False, lower=False, rule=True)
        except Exception:  # noqa: BLE001 - vinorm hay lỗi trên macOS
            pass
    return builtin_normalize(text)


def split_chunks(text, max_chars=180, min_words=None):
    """Tách câu cho giọng đọc AI: câu quá dài thì cắt theo dấu phẩy,
    câu quá ngắn (<10 từ, AI hay đọc vấp/thừa tiếng) thì gộp với câu kế bên."""
    if min_words is None:
        min_words = config.MIN_WORDS_SENTENCE
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    pieces = []
    for s in sents:
        if len(s) <= max_chars:
            pieces.append(s)
            continue
        buf = ""
        for part in re.split(r"(?<=,)\s+", s):
            if buf and len(buf) + len(part) + 1 > max_chars:
                pieces.append(buf.strip())
                buf = part
            else:
                buf = f"{buf} {part}".strip()
        if buf:
            pieces.append(buf)
    merged = []
    for p in pieces:
        if merged and (len(p.split()) < min_words or len(merged[-1].split()) < min_words) \
                and len(merged[-1]) + len(p) + 1 <= max_chars + 60:
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return [m if m[-1] in ".!?" else m + "." for m in merged]
