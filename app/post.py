"""Đăng các video đã làm xong lên một hoặc nhiều fanpage.

  python -m app.post --list                                        # xem các fanpage đã cấu hình
  python -m app.post output/2026-11-14_0930_abc                    # đăng lên mọi trang đang bật
  python -m app.post output/2026-11-14_0930_abc --pages khoahoc    # chỉ 1 trang
  python -m app.post --pending --pages khoahoc,nauan               # mọi video chưa đăng lên các trang này
  python -m app.post output/abc --mode draft                       # ghi đè chế độ đăng
  python -m app.post --comments                                    # bình luận link cho bài đã lên
  python -m app.post --comment-status --verify                     # xem bình luận đã lên chưa, có bị ẩn không
  python -m app.post --retry-comments                              # thử lại bình luận bị lỗi (sau khi sửa token)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from app import facebook  # noqa: E402
from app.utils import log  # noqa: E402


def show_queue(pages):
    import time
    from datetime import datetime

    from app.utils import read_json

    print("Video đang chờ đăng:")
    n = 0
    if config.OUTPUT_DIR.exists():
        for d in sorted(config.OUTPUT_DIR.iterdir()):
            if d.is_dir() and (d / "targets.json").exists() and any(d.glob("*.mp4")):
                done = facebook._load_records(d)
                sel = read_json(d / "targets.json").get("pages", "all")
                todo = [p["key"] for p in facebook.resolve_pages(sel) if done.get(p["key"], {}).get("status") != "done"]
                if todo:
                    n += 1
                    print(f"  {d.name}  -> {', '.join(todo)}")
    print(f"  ({n} video)" if n else "  (trống)")
    state = facebook._load_state()
    print("\nLịch đã hẹn sắp tới:")
    for p in pages:
        up = sorted(t for t in state.get(p["key"], {}).get("slots", []) if t > time.time())
        h0, h1 = p["post_hours"]
        when = ("giờ " + ", ".join(f"{h:02d}:{m:02d}" for h, m in p["post_times"])) if p.get("post_times") else f"{h0}h-{h1}h"
        print(f"  [{p['key']}] {p['posts_per_day']} bài/ngày, {when}: "
              + (", ".join(datetime.fromtimestamp(t).strftime("%d/%m %H:%M") for t in up[:12]) or "chưa có"))


def main():
    ap = argparse.ArgumentParser(description="Đăng video lên Facebook Fanpage (Reels)")
    ap.add_argument("folders", nargs="*", help="thư mục trong output/")
    ap.add_argument("--pages", default="all", help="all | khoahoc | khoahoc,nauan")
    ap.add_argument("--pending", action="store_true", help="mọi thư mục còn trang chưa đăng")
    ap.add_argument("--mode", choices=facebook.MODES, help="ghi đè mode của từng trang")
    ap.add_argument("--force", action="store_true", help="đăng lại dù đã đăng (cẩn thận trùng bài)")
    ap.add_argument("--list", action="store_true", help="liệt kê fanpage đã cấu hình")
    ap.add_argument("--comments", action="store_true", help="đăng bình luận link cho các bài đã lên mà chưa có")
    ap.add_argument("--auto", action="store_true", help="đăng tiếp hàng chờ + bình luận (dùng cho chạy nền)")
    ap.add_argument("--queue", action="store_true", help="xem hàng chờ và lịch đăng sắp tới")
    ap.add_argument("--comment-status", action="store_true", help="xem tình trạng bình luận các bài gần đây")
    ap.add_argument("--verify", action="store_true", help="dùng kèm --comment-status: hỏi lại Facebook bình luận còn/bị ẩn")
    ap.add_argument("--retry-comments", action="store_true", help="thử lại các bình luận đã dừng vì lỗi")
    args = ap.parse_args()

    if args.list:
        pages = facebook.load_pages()
        if not pages:
            print("Chưa có fanpage nào. Chạy: python scripts/fb_token.py <user_token>")
        for p in pages.values():
            print(f"  {p['key']:<15} {'bật' if p['enabled'] else 'TẮT':<4} {p['mode']:<10} {p['name']} ({p['id']})")
        return

    pages = facebook.resolve_pages(args.pages)
    if args.auto:
        facebook.process_queue()
        # facebook.process_pending_comments(pages)
        return
    if args.queue:
        show_queue(pages)
        return
    if args.comment_status:
        facebook.comment_status(pages, verify=args.verify)
        return
    if args.retry_comments:
        facebook.retry_failed_comments(pages)
        facebook.process_pending_comments(pages)
        return
    if args.comments:
        facebook.process_pending_comments(pages)
        return
    folders = [Path(f) for f in args.folders]
    if args.pending:
        for d in sorted(config.OUTPUT_DIR.iterdir()):
            if not d.is_dir() or d.name.startswith(".") or not any(p.name != "video_noaudio.mp4" for p in d.glob("*.mp4")):
                continue
            done = facebook._load_records(d)
            if any(p["key"] not in done for p in pages):
                folders.append(d)
    if not folders:
        ap.error("cần thư mục, hoặc --pending (hiện không còn video nào chưa đăng)")

    total_ok = total_err = 0
    for d in folders:
        try:
            res, err = facebook.post_folder(d, pages, mode=args.mode, force=args.force)
            from app.clean import auto_clean

            auto_clean(d, list(res) + list(err))
            total_ok += len(res)
            total_err += len(err)
        except Exception as e:  # noqa: BLE001
            total_err += 1
            log(f"LỖI {d.name}: {e}")
    log(f"Xong: {total_ok} lượt đăng thành công, {total_err} lỗi, trên {len(folders)} video")


if __name__ == "__main__":
    main()
