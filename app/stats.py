"""Lấy số liệu thật của các Reels đã đăng để biết video nào giữ chân người xem.

  python -m app.stats                 # mọi trang, 30 ngày gần nhất
  python -m app.stats --pages panda --days 14

In bảng: lượt xem, thời gian xem trung bình, % xem (thời gian xem TB / độ dài video), tương tác.
Lưu output/stats.json để `python -m app.topics` học theo video nhiều/ít người xem.

Cần token có quyền read_insights (thêm quyền này khi tạo token rồi chạy lại scripts/fb_token.py).
Tên chỉ số của Meta thay đổi theo thời gian, nên script tự dò chỉ số nào còn dùng được.
"""
import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from app import facebook  # noqa: E402
from app.utils import log, write_json  # noqa: E402

# (tên chỉ số của Meta, tên trong báo cáo). Nhiều tên cho cùng một ý: lấy cái đầu tiên có dữ liệu.
METRICS = [
    ("fb_reels_total_plays", "plays"),
    ("blue_reels_play_count", "plays"),
    ("post_video_views", "plays"),
    ("fb_reels_replay_count", "replays"),
    ("post_video_avg_time_watched", "avg_watch_ms"),
    ("post_video_view_time", "watch_time_ms"),
    ("post_total_media_view_unique", "reach"),
    ("post_impressions_unique", "reach"),
    ("post_video_followers", "follows"),
    ("post_video_social_actions", "social"),
    ("post_video_likes_by_reaction_type", "reactions"),
]
_usable = None  # danh sách chỉ số Facebook còn chấp nhận (dò 1 lần mỗi lượt chạy)


def _get(url, params):
    return facebook._json(requests.get(url, params=params, timeout=30))


def _insights(page, video_id, names):
    data = _get(f"{facebook._graph()}/{video_id}/video_insights",
                {"metric": ",".join(names), "access_token": page["token"]})
    return {d["name"]: (d.get("values") or [{}])[0].get("value") for d in data.get("data", [])}


def _probe(page, video_id):
    """Thử cả nhóm; nếu Facebook báo có chỉ số không hợp lệ thì thử từng cái để giữ lại cái dùng được."""
    global _usable
    names = [m for m, _ in METRICS]
    try:
        _insights(page, video_id, names)
        _usable = names
    except RuntimeError as e:
        if "permission" in str(e).lower() or "(#200)" in str(e) or "(#10)" in str(e):
            raise
        found = []
        for n in names:
            try:
                _insights(page, video_id, [n])
                found.append(n)
            except RuntimeError:
                continue
        if not found:  # không chỉ số nào chạy: lỗi do chính reel này (đã xoá, lỗi tạm thời), để reel sau dò lại
            raise
        _usable = found
    return _usable


def _total(v):
    if isinstance(v, dict):
        return sum(x for x in v.values() if isinstance(x, (int, float)))
    return v if isinstance(v, (int, float)) else None


def fetch_reel(page, video_id):
    """Trả về dict số liệu đã chuẩn hoá cho 1 reel (thiếu chỉ số nào thì bỏ trống)."""
    if _usable is None:
        _probe(page, video_id)
    raw = _insights(page, video_id, _usable) if _usable else {}
    out = {}
    for name, key in METRICS:
        val = _total(raw.get(name))
        if val is not None and out.get(key) in (None, 0):
            out[key] = val
    try:
        info = _get(f"{facebook._graph()}/{video_id}", {"fields": "length", "access_token": page["token"]})
        out["length_s"] = float(info.get("length") or 0)
    except RuntimeError:
        out["length_s"] = 0.0
    if out.get("avg_watch_ms") and out.get("length_s"):
        out["watched_pct"] = round(min(100.0, out["avg_watch_ms"] / 10 / out["length_s"]), 1)
    out["engagement"] = (out.get("social") or 0) + (out.get("reactions") or 0)
    return out


def collect(pages, days):
    facebook.sync_ledger()
    by_key = {p["key"]: p for p in pages}
    cutoff, now, rows = time.time() - days * 86400, time.time(), []
    for folder, entry in facebook.load_ledger().items():
        for key, rec in entry.get("pages", {}).items():
            page = by_key.get(key)
            live_at = rec.get("scheduled_for") or rec.get("time") or 0
            if not page or rec.get("status") != "done" or rec.get("mode") == "draft":
                continue
            if live_at < cutoff or live_at > now - 3600:  # chưa lên hoặc lên chưa đủ 1 giờ
                continue
            try:
                m = fetch_reel(page, rec["video_id"])
            except RuntimeError as e:
                msg = str(e)
                if "permission" in msg.lower() or "(#200)" in msg or "(#10)" in msg:
                    raise SystemExit(
                        f"Facebook từ chối đọc số liệu: {msg[:200]}\n"
                        "-> Token cần quyền read_insights (và pages_read_engagement). Tạo token mới có quyền này "
                        "trong Graph API Explorer rồi chạy: python scripts/fb_token.py <token>"
                    ) from None
                log(f"  [{key}] {folder}: không lấy được số liệu ({msg[:100]})")
                continue
            rows.append({"page": key, "folder": folder, "title": entry.get("title") or folder,
                         "video_id": rec["video_id"], "url": rec.get("url", ""),
                         "posted_at": int(live_at), "hour": datetime.fromtimestamp(live_at).hour, **m})
    return rows


def _median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 0


def report(rows):
    if not rows:
        print("Chưa có reel nào đã lên đủ 1 giờ trong khoảng thời gian này.")
        return
    for key in sorted({r["page"] for r in rows}):
        mine = sorted((r for r in rows if r["page"] == key), key=lambda r: r.get("plays") or 0, reverse=True)
        plays = [r.get("plays") or 0 for r in mine]
        pct = [r["watched_pct"] for r in mine if r.get("watched_pct")]
        print(f"\n=== {key}: {len(mine)} reel | lượt xem trung vị {_median(plays)} | "
              f"% xem trung vị {(_median(pct) if pct else 0):.0f}% ===")
        print(f"{'Lượt xem':>9} {'Xem TB':>7} {'% xem':>6} {'T.tác':>6} {'Giờ':>4}  Tiêu đề")
        for r in mine:
            avg = f"{r['avg_watch_ms'] / 1000:.1f}s" if r.get("avg_watch_ms") else "-"
            wp = f"{r['watched_pct']:.0f}%" if r.get("watched_pct") else "-"
            print(f"{r.get('plays') or 0:>9} {avg:>7} {wp:>6} {r.get('engagement') or 0:>6} "
                  f"{r['hour']:>3}h  {r['title'][:60]}")
        by_hour = {}
        for r in mine:
            by_hour.setdefault(r["hour"], []).append(r.get("plays") or 0)
        if len(by_hour) > 1 and len(mine) >= 8:
            best = sorted(((_median(v), h, len(v)) for h, v in by_hour.items() if len(v) >= 2), reverse=True)[:3]
            if best:
                print("Giờ đăng có lượt xem trung vị cao nhất: "
                      + ", ".join(f"{h}h ({m} lượt, {n} bài)" for m, h, n in best))
        if pct and _median(pct) < 35:
            print("Gợi ý: người xem rời sớm (xem dưới 35% video). Ưu tiên sửa câu mở đầu và rút ngắn video.")
    print("\nĐã lưu output/stats.json. Chạy `python -m app.topics --page <trang>` để gợi ý chủ đề theo số liệu này.")


def main():
    ap = argparse.ArgumentParser(description="Số liệu Reels đã đăng")
    ap.add_argument("--pages", default="all")
    ap.add_argument("--days", type=int, default=30)
    args = ap.parse_args()
    rows = collect(facebook.resolve_pages(args.pages), args.days)
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_json(config.OUTPUT_DIR / "stats.json", {"updated": int(time.time()), "reels": rows})
    report(rows)


if __name__ == "__main__":
    main()
