"""Rà soát cấu hình theo các yếu tố ảnh hưởng tới lượt xem: python -m app.audit

Chỉ đọc cấu hình và in khuyến nghị, không sửa gì. Mỗi khuyến nghị nêu rõ lý do.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from app import facebook  # noqa: E402
from app.topics import format_risk  # noqa: E402

GENERIC_TAGS = {"#xuhuong", "#viral", "#fyp", "#trending", "#reels", "#foryou", "#xuhuongtiktok", "#hot"}


def audit_page(p):
    out = []
    if not p.get("niche"):
        out.append('thiếu "niche"/"audience": kịch bản sẽ chung chung, Facebook khó biết nên đề xuất cho ai. '
                   'Thêm ví dụ "niche": "mẹo nấu ăn nhanh cho người đi làm".')
    suffix = p.get("caption_suffix", "")
    if facebook.has_link(suffix):
        out.append("caption_suffix có link: Meta cho biết caption không link được phân phối tốt hơn. "
                   "Nên bỏ link khỏi caption (để ở phần giới thiệu trang).")
    tags = [t.lower() for t in re.findall(r"#\w+", suffix)]
    generic = [t for t in tags if t in GENERIC_TAGS]
    if generic:
        out.append(f"caption_suffix dùng hashtag chung chung {generic}: không giúp Facebook hiểu nội dung, "
                   "lại chiếm chỗ trong giới hạn 5 hashtag. Nên bỏ.")
    if len(tags) > 2:
        out.append(f"caption_suffix có {len(tags)} hashtag cố định: chỉ nên giữ 1-2 hashtag đúng lĩnh vực của trang.")
    if p.get("posts_per_day", 0) > 4:
        out.append(f"đang đặt {p['posts_per_day']} bài/ngày: đăng dày nội dung cùng khuôn dễ bị coi là sản xuất hàng loạt "
                   "và các bài tự giành người xem của nhau. Nên 2-3 bài/ngày, mỗi bài đạt điểm kịch bản cao.")
    if p.get("daily_limit", 25) < p.get("posts_per_day", 0):
        out.append(f"daily_limit ({p['daily_limit']}) nhỏ hơn posts_per_day: hàng chờ sẽ không bao giờ đăng kịp.")
    if not p.get("post_times") and p.get("post_hours", (7, 22))[1] <= 18:
        out.append(f"khung giờ {p['post_hours'][0]}h-{p['post_hours'][1]}h bỏ lỡ buổi tối, lúc nhiều người lướt Reels. "
                   'Thử "post_times": ["11:45", "19:30", "21:15"], rồi xem `python -m app.stats` để chỉnh theo số liệu thật.')
    if p.get("first_comment") and facebook.has_link(p["first_comment"]):
        out.append("first_comment chứa link: cần quyền pages_manage_engagement; link rút gọn bán hàng lặp lại dễ bị ẩn vì spam.")
    return out


def audit_topics(path=None):
    path = Path(path or config.ROOT / "topics.txt")
    if not path.exists():
        return []
    rows = [l.strip() for l in path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    risky = [(l.split("|", 1)[-1].strip(), format_risk(l.split("|", 1)[-1].strip())) for l in rows]
    risky = [(t, r) for t, r in risky if r]
    multi = [l for l in rows if "|" in l and "," in l.split("|", 1)[0]]
    out = []
    if risky:
        out.append(f"{len(risky)}/{len(rows)} chủ đề hứa cảnh quay thật hoặc trải nghiệm cá nhân mà video giọng đọc "
                   f"không đáp ứng được (ví dụ: \"{risky[0][0]}\" -> {risky[0][1]}). Người xem thấy lệch kỳ vọng sẽ lướt đi. "
                   "Tạo chủ đề hợp định dạng: python -m app.topics --page <trang> -n 20 --append")
    if multi:
        out.append(f"{len(multi)} chủ đề đăng cùng lúc lên nhiều trang: video trùng nhau giữa các trang bị giảm phân phối bản sao.")
    return out


def main():
    total = 0
    for p in facebook.load_pages().values():
        if not p.get("enabled", True):
            continue
        notes = audit_page(p)
        total += len(notes)
        print(f"\n[{p['key']}] {p['name']}: " + ("ổn" if not notes else f"{len(notes)} điểm cần xem"))
        for n in notes:
            print(f"  - {n}")
    notes = audit_topics()
    total += len(notes)
    if notes:
        print("\n[topics.txt]")
        for n in notes:
            print(f"  - {n}")
    music = [f for f in config.MUSIC_DIR.glob("*") if f.suffix.lower() in (".mp3", ".m4a", ".wav", ".aac")]
    if config.MUSIC_ENABLED and not music:
        total += 1
        print("\n[âm thanh]\n  - assets/music/ chưa có nhạc nền: video chỉ có giọng đọc nghe khô. "
              "Bỏ 3-5 bài nhạc không lời, không bản quyền vào đó.")
    print(f"\nTổng: {total} khuyến nghị." if total else "\nCấu hình ổn.")


if __name__ == "__main__":
    main()
