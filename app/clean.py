"""Dọn dẹp các video ĐÃ ĐĂNG để tiết kiệm ổ đĩa.

Mặc định (AUTO_CLEAN=folder) xoá cả thư mục video; lịch sử đăng, link video và bình luận
đang chờ được giữ trong output/fb_history.json nên không mất gì.

  python -m app.clean                 # dọn mọi video đã đăng thành công (xem trước + hỏi xác nhận)
  python -m app.clean --yes           # dọn luôn, không hỏi
  python -m app.clean --purge-days 30 # xoá HẲN thư mục của bài đã đăng hơn 30 ngày
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from app.utils import log, read_json  # noqa: E402

KEEP = {"script.json", "caption.txt", "comment.txt", "facebook.json"}


def _records(workdir):
    p = Path(workdir) / "facebook.json"
    if not p.exists():
        return {}
    rec = read_json(p)
    return {"default": rec} if "video_id" in rec else rec


def target_keys(workdir):
    """Các trang video này PHẢI đăng lên (theo targets.json). Thiếu file hoặc không đọc được cấu hình thì trả []."""
    p = Path(workdir) / "targets.json"
    if not p.exists():
        return []
    sel = str(read_json(p).get("pages") or "all")
    if sel != "all":
        return [k.strip() for k in sel.split(",") if k.strip()]
    try:
        from app.facebook import load_pages

        return [k for k, pg in load_pages().items() if pg.get("enabled", True)]
    except Exception:  # noqa: BLE001
        return []


def is_fully_posted(workdir, page_keys=None):
    """True khi mọi trang (hoặc các trang chỉ định) đều đã đăng xong video này."""
    recs = _records(workdir)
    if not recs:
        return False
    keys = page_keys or target_keys(workdir) or list(recs)
    return all(recs.get(k, {}).get("status") == "done" for k in keys)


def _size(path):
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def media_items(workdir):
    return [p for p in Path(workdir).iterdir() if p.name not in KEEP]


def clean_folder(workdir, dry_run=False):
    """Xoá file nặng trong 1 thư mục video. Trả về số byte giải phóng."""
    freed = 0
    for p in media_items(workdir):
        freed += _size(p)
        if not dry_run:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    return freed


def auto_clean(workdir, page_keys=None):
    """Gọi sau khi đăng: chỉ dọn khi mọi trang đều đã đăng thành công."""
    mode = config.AUTO_CLEAN
    if mode == "off":
        return 0
    if not is_fully_posted(workdir, page_keys):
        log("  Chưa đăng đủ các trang, giữ lại video để đăng lại")
        return 0
    from app.facebook import sync_ledger

    sync_ledger()  # chắc chắn lịch sử đăng + bình luận chờ đã nằm trong fb_history.json
    workdir = Path(workdir)
    if mode == "folder":
        freed = _size(workdir)
        shutil.rmtree(workdir, ignore_errors=True)
        log(f"  Đã xoá thư mục video, giải phóng {freed / 1e6:.0f}MB")
        return freed
    freed = clean_folder(workdir)
    log(f"  Đã dọn file nặng, giải phóng {freed / 1e6:.0f}MB")
    return freed


WORK_ITEMS = ("images", "audio", "clips", "scenes", "video_noaudio.mp4", "narration.wav", "subs.ass")


def final_videos(workdir):
    return [p for p in Path(workdir).glob("*.mp4") if p.name != "video_noaudio.mp4" and not p.name.endswith(".raw.mp4")]


def slim_folder(workdir):
    """Video đã làm xong: xoá file trung gian (ảnh, âm thanh, clip...), chỉ giữ video cuối. Trả về byte giải phóng."""
    workdir = Path(workdir)
    if not final_videos(workdir):
        return 0
    freed = 0
    for name in WORK_ITEMS:
        p = workdir / name
        if p.exists():
            freed += _size(p)
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    return freed


def disk_free_gb():
    target = config.OUTPUT_DIR if config.OUTPUT_DIR.exists() else config.ROOT
    return shutil.disk_usage(target).free / 1e9


def queued_count():
    """Số video đã làm xong, đang chờ đăng."""
    if not config.OUTPUT_DIR.exists():
        return 0
    n = 0
    for d in config.OUTPUT_DIR.iterdir():
        if d.is_dir() and (d / "targets.json").exists() and final_videos(d) and not is_fully_posted(d):
            n += 1
    return n


def _fmt(n):
    return f"{n / 1e9:.2f}GB" if n >= 1e9 else f"{n / 1e6:.0f}MB"


def main():
    ap = argparse.ArgumentParser(description="Dọn video/ảnh của các bài đã đăng")
    ap.add_argument("--yes", action="store_true", help="không hỏi xác nhận")
    ap.add_argument("--purge-days", type=int, help="xoá hẳn thư mục bài đã đăng lâu hơn N ngày")
    args = ap.parse_args()

    if not config.OUTPUT_DIR.exists():
        print("Chưa có thư mục output.")
        return
    dirs = [d for d in sorted(config.OUTPUT_DIR.iterdir())
            if d.is_dir() and d.name != "voice_test" and not d.name.startswith(".")]
    posted = [d for d in dirs if is_fully_posted(d)]
    not_posted = len(dirs) - len(posted)

    if args.purge_days is not None:
        cutoff = time.time() - args.purge_days * 86400
        targets = [d for d in posted if max(r.get("time", 0) for r in _records(d).values()) < cutoff]
        # bài còn chờ bình luận thì chưa xoá hẳn
        targets = [d for d in targets if not any(r.get("comment_pending") for r in _records(d).values())]
        total = sum(_size(d) for d in targets)
        print(f"Sẽ xoá HẲN {len(targets)} thư mục đăng hơn {args.purge_days} ngày ({_fmt(total)}).")
        if targets and (args.yes or input("Tiếp tục? (y/N) ").strip().lower() == "y"):
            for d in targets:
                shutil.rmtree(d)
            print("Đã xoá.")
        return

    from app.facebook import sync_ledger

    sync_ledger()  # lưu lịch sử đăng trước khi xoá
    whole = config.AUTO_CLEAN != "media"
    now = time.time()
    plan = []  # (thư mục, kiểu dọn, dung lượng)
    for d in dirs:
        if d in posted:
            n = _size(d) if whole else clean_folder(d, dry_run=True)
            if n:
                plan.append((d, "đã đăng -> xoá" if whole else "đã đăng -> bỏ file nặng", n))
        elif final_videos(d):
            n = sum(_size(d / x) for x in WORK_ITEMS if (d / x).exists())
            if n:
                plan.append((d, "chờ đăng -> bỏ file trung gian, giữ video", n))
        elif now - d.stat().st_mtime > 3600:  # dở dang (lỗi giữa chừng, hết dung lượng...)
            plan.append((d, "làm dở/lỗi -> xoá", _size(d)))
    total = sum(n for *_, n in plan)
    print(f"Ổ đĩa còn trống {disk_free_gb():.1f}GB. Có thể giải phóng thêm {_fmt(total)}:")
    groups = {}
    for d, kind, n in plan:
        g = groups.setdefault(kind, [0, 0])
        g[0] += 1
        g[1] += n
    for kind, (cnt, n) in groups.items():
        print(f"  {cnt:>4} video  {kind:<45} {_fmt(n)}")
    if not plan:
        return
    print("Video chờ đăng vẫn được GIỮ (chỉ bỏ ảnh/âm thanh trung gian). Video làm dở sẽ phải làm lại.")
    if args.yes or input("Tiếp tục? (y/N) ").strip().lower() == "y":
        for d, kind, _ in plan:
            if kind.startswith("đã đăng"):
                shutil.rmtree(d) if whole else clean_folder(d)
            elif kind.startswith("chờ đăng"):
                slim_folder(d)
            else:
                shutil.rmtree(d, ignore_errors=True)
        print(f"Xong. Ổ đĩa còn trống {disk_free_gb():.1f}GB.")


if __name__ == "__main__":
    main()
