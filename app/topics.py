"""Gợi ý chủ đề hợp với trang và hợp với định dạng "giọng đọc + hình minh hoạ".

  python -m app.topics --page panda -n 15            # in ra 15 chủ đề tốt nhất
  python -m app.topics --page panda -n 15 --append   # ghi thêm vào topics.txt (dạng "panda | chủ đề")

Tự tránh chủ đề đã làm (topics.txt + lịch sử đăng) và, nếu đã chạy `python -m app.stats`,
học từ các video nhiều/ít người xem nhất của chính trang đó.
"""
import argparse
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from app.utils import log, read_json  # noqa: E402

# Chủ đề hứa hẹn cảnh quay thật / trải nghiệm cá nhân mà video giọng đọc + hình minh hoạ không làm được
_RISKY = [
    (r"^(thử|thử thách|trải nghiệm|review|đánh giá|mở hộp|unbox)\b", "cần tự trải nghiệm/quay thật"),
    (r"^(một ngày|24 giờ|một vòng|dạo|ghé thăm)\b", "cần quay thực tế"),
    (r"\b(hậu trường|bên trong một|cận cảnh quy trình|vlog)\b", "cần cảnh quay thực tế"),
    (r"\b(hôm nay|hôm qua|mới nhất|vừa xảy ra|tin nóng)\b", "phụ thuộc tin tức mới (AI dễ sai)"),
]
_STOP = set("là có của và những các một cho với khi thì mà ở trong ra vì sao như thế nào gì được không lại "
            "bạn mình này đó đến từ về nhất rất cũng đã sẽ đang hay hoặc nên phải".split())


def format_risk(topic):
    low = topic.strip().lower()
    for pat, why in _RISKY:
        if re.search(pat, low):
            return why
    return ""


def _tokens(text):
    text = unicodedata.normalize("NFC", text.lower())
    return {w for w in re.findall(r"\w+", text, flags=re.UNICODE) if w not in _STOP and len(w) > 1}


def similar(a, b, threshold=0.55):
    """Hai chủ đề trùng ý nếu chia sẻ phần lớn từ khoá (Jaccard trên từ đã bỏ hư từ)."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / len(ta | tb) >= threshold


def done_topics(topics_file=None):
    """Chủ đề đã làm: mọi dòng trong topics.txt + tiêu đề trong lịch sử đăng."""
    out = []
    f = Path(topics_file or config.ROOT / "topics.txt")
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip().lstrip("#").strip()
            if line:
                out.append(line.split("|", 1)[-1].strip())
    hist = config.OUTPUT_DIR / "fb_history.json"
    if hist.exists():
        out += [e.get("title", "") for e in read_json(hist).values() if e.get("title")]
    return [t for t in out if t]


def learned_block(page_key):
    """Tóm tắt video nào của trang được xem nhiều/ít (từ output/stats.json) để định hướng chủ đề mới."""
    p = config.OUTPUT_DIR / "stats.json"
    if not p.exists():
        return ""
    rows = [r for r in read_json(p).get("reels", []) if r.get("page") == page_key and r.get("plays") is not None]
    if len(rows) < 6:
        return ""
    rows.sort(key=lambda r: r["plays"], reverse=True)
    top = "\n".join(f"- {r['title']} ({r['plays']} lượt xem)" for r in rows[:5])
    low = "\n".join(f"- {r['title']} ({r['plays']} lượt xem)" for r in rows[-5:])
    return (f"\nDỮ LIỆU THẬT của trang này.\nVideo được xem NHIỀU nhất (làm thêm kiểu này):\n{top}\n"
            f"Video được xem ÍT nhất (tránh kiểu này):\n{low}\n")


def pick(candidates, done, count, min_score=7):
    """Lọc: đủ điểm, hợp định dạng, không trùng chủ đề cũ, không trùng nhau. Xếp theo điểm."""
    scored = []
    for c in candidates or []:
        if not isinstance(c, dict):  # LLM trả sai dạng (chuỗi trần, null): bỏ qua thay vì crash
            continue
        t = re.sub(r"\s+", " ", str(c.get("topic", ""))).strip().strip('"')
        try:
            cur, fit = float(c.get("to_mo", 0)), float(c.get("hop_dinh_dang", 0))
        except (TypeError, ValueError):
            continue
        if not t or len(t.split()) < 4 or cur < min_score or fit < min_score or format_risk(t):
            continue
        scored.append((cur + fit, t))
    scored.sort(reverse=True)
    out = []
    for _, t in scored:
        if any(similar(t, d) for d in done) or any(similar(t, o) for o in out):
            continue
        out.append(t)
        if len(out) >= count:
            break
    return out


def suggest(profile, count, done, page_key=""):
    from app import llm
    from app.prompts import build_topics_messages

    msgs = build_topics_messages(profile, count * 2 + 4, done, learned_block(page_key))
    data, provider = llm.ask_json(msgs, 0.9)
    cands = data.get("topics") if isinstance(data, dict) else None
    cands = cands if isinstance(cands, list) else []
    log(f"Gợi ý chủ đề bằng {provider}: {len(cands)} ứng viên")
    return pick(cands, done, count)


def main():
    ap = argparse.ArgumentParser(description="Gợi ý chủ đề video hợp với trang")
    ap.add_argument("--page", help="tên trang trong pages.json (để lấy niche/audience/tone)")
    ap.add_argument("-n", type=int, default=10, help="số chủ đề cần")
    ap.add_argument("--file", default=str(config.ROOT / "topics.txt"))
    ap.add_argument("--append", action="store_true", help="ghi thêm vào file chủ đề")
    args = ap.parse_args()

    profile = None
    if args.page:
        from app import facebook

        pages = facebook.load_pages()
        if args.page not in pages:
            raise SystemExit(f"Không có trang '{args.page}'. Các trang: {', '.join(pages)}")
        profile = {k: pages[args.page].get(k, "") for k in ("niche", "audience", "tone")}
        if not profile["niche"]:
            log(f"LƯU Ý: trang '{args.page}' chưa khai báo \"niche\" trong pages.json nên chủ đề sẽ chung chung")
    topics = suggest(profile, args.n, done_topics(args.file), args.page or "")
    if not topics:
        raise SystemExit("Không có chủ đề nào đạt. Thử lại, hoặc mô tả niche/audience của trang cụ thể hơn.")
    lines = [f"{args.page} | {t}" if args.page else t for t in topics]
    print("\n".join(lines))
    if args.append:
        with open(args.file, "a", encoding="utf-8") as f:
            f.write("\n" + "\n".join(lines) + "\n")
        log(f"Đã ghi {len(lines)} chủ đề vào {args.file}")


if __name__ == "__main__":
    main()
