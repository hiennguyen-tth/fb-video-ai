"""Đăng video lên MỘT hoặc NHIỀU Facebook Fanpage dạng Reels (Reels Publishing API).

Luồng 3 bước cho mỗi trang: start (graph.facebook.com) -> upload bytes (rupload.facebook.com) -> finish.
Mỗi thư mục output có facebook.json ghi kết quả THEO TỪNG TRANG để không bao giờ đăng trùng.
Mỗi trang có giới hạn ngày và lịch hẹn giờ riêng (output/fb_state.json).
"""
import json
import os
import re
import time
from contextlib import contextmanager
import zlib
from datetime import datetime
from pathlib import Path

import requests

import config
from app.utils import log, read_json, write_json

MODES = ("published", "draft", "scheduled")


# ---------------- Danh sách fanpage ----------------
def _hours(spec):
    """'7-22' -> (7, 22): chỉ đăng trong khung giờ này (giờ trên máy)."""
    try:
        a, b = [int(x) for x in str(spec).replace(" ", "").split("-")]
        if 0 <= a < b <= 24:
            return a, b
    except ValueError:
        pass
    return 7, 22


def _times(spec):
    """'11:45, 19:30' hoặc ["11:45", "19:30"] -> [(11, 45), (19, 30)] đã sắp xếp; sai định dạng thì bỏ qua."""
    items = spec if isinstance(spec, (list, tuple)) else str(spec or "").split(",")
    out = set()
    for it in items:
        try:
            h, m = str(it).strip().split(":")
            if 0 <= int(h) < 24 and 0 <= int(m) < 60:
                out.add((int(h), int(m)))
        except ValueError:
            continue
    return sorted(out)


class QueueLater(RuntimeError):
    """Chưa đăng được lúc này (hết lượt trong ngày / ngoài khung giờ): để trong hàng chờ, đăng sau."""


def load_pages():
    """Trả về dict {key: page}. Ưu tiên pages.json, không có thì dùng FB_PAGE_ID/TOKEN trong .env."""
    pages = {}
    if config.PAGES_FILE.exists():
        raw = read_json(config.PAGES_FILE)
        for key, p in raw.items():
            if key.startswith("_") or not isinstance(p, dict):
                continue
            pages[key] = {
                "key": key,
                "name": p.get("name", key),
                "id": str(p.get("id", "")),
                "token": p.get("token", ""),
                "enabled": p.get("enabled", True),
                "mode": p.get("mode", config.FB_POST_MODE),
                "interval_min": int(p.get("interval_min", config.FB_SCHEDULE_INTERVAL_MIN)),
                "daily_limit": int(p.get("daily_limit", config.FB_DAILY_LIMIT)),
                "caption_suffix": p.get("caption_suffix", ""),
                "first_comment": p.get("first_comment", ""),
                "posts_per_day": int(p.get("posts_per_day", config.FB_POSTS_PER_DAY)),
                "post_hours": _hours(p.get("post_hours", config.FB_POST_HOURS)),
                "post_times": _times(p.get("post_times", config.FB_POST_TIMES)),
                "niche": p.get("niche", ""),
                "audience": p.get("audience", ""),
                "tone": p.get("tone", ""),
            }
            if pages[key]["post_times"]:
                pages[key]["posts_per_day"] = len(pages[key]["post_times"])
    elif config.FB_PAGE_ID and config.FB_PAGE_TOKEN:
        pages["default"] = {
            "key": "default", "name": "default", "id": config.FB_PAGE_ID, "token": config.FB_PAGE_TOKEN,
            "enabled": True, "mode": config.FB_POST_MODE, "interval_min": config.FB_SCHEDULE_INTERVAL_MIN,
            "daily_limit": config.FB_DAILY_LIMIT, "caption_suffix": "",
            "first_comment": config.FB_FIRST_COMMENT or "",
            "posts_per_day": config.FB_POSTS_PER_DAY, "post_hours": _hours(config.FB_POST_HOURS),
            "post_times": _times(config.FB_POST_TIMES), "niche": "", "audience": "", "tone": "",
        }
        if pages["default"]["post_times"]:
            pages["default"]["posts_per_day"] = len(pages["default"]["post_times"])
    return pages


def resolve_pages(selector):
    """selector: 'all' | 'khoahoc' | 'khoahoc,nauan'. Trả về danh sách page đã kiểm tra."""
    pages = load_pages()
    if not pages:
        raise SystemExit(
            "Chưa cấu hình fanpage. Chạy: python scripts/fb_token.py <user_token> "
            "(tạo pages.json) hoặc điền FB_PAGE_ID/FB_PAGE_TOKEN vào .env"
        )
    if not selector or selector == "all":
        chosen = [p for p in pages.values() if p["enabled"]]
    else:
        keys = [k.strip() for k in selector.split(",") if k.strip()]
        unknown = [k for k in keys if k not in pages]
        if unknown:
            raise SystemExit(f"Không có fanpage {unknown}. Các trang hiện có: {', '.join(pages)}")
        chosen = [pages[k] for k in keys]
    for p in chosen:
        if not (p["id"] and p["token"]):
            raise SystemExit(f"Fanpage '{p['key']}' thiếu id hoặc token")
        if p["mode"] not in MODES:
            raise SystemExit(f"Fanpage '{p['key']}': mode phải là một trong {MODES}")
    if not chosen:
        raise SystemExit("Không có fanpage nào đang bật (enabled: true)")
    return chosen


def check_config(selector="all"):
    return resolve_pages(selector)


# ---------------- Gọi API ----------------
def _graph():
    return f"https://graph.facebook.com/{config.FB_GRAPH_VERSION}"


def _json(r):
    try:
        data = r.json()
    except ValueError:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}") from None
    if r.status_code != 200 or (isinstance(data, dict) and "error" in data):
        err = data.get("error", data) if isinstance(data, dict) else data
        msg = err.get("message", err) if isinstance(err, dict) else err
        raise RuntimeError(f"{GRAPH_ERR}: {msg}")
    return data


def start_session(page):
    r = requests.post(
        f"{_graph()}/{page['id']}/video_reels",
        data={"upload_phase": "start", "access_token": page["token"]},
        timeout=60,
    )
    d = _json(r)
    url = d.get("upload_url") or f"https://rupload.facebook.com/video-upload/{config.FB_GRAPH_VERSION}/{d['video_id']}"
    return d["video_id"], url


def upload_bytes(page, upload_url, video_path):
    size = Path(video_path).stat().st_size
    with open(video_path, "rb") as f:
        r = requests.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {page['token']}",  # chú ý: OAuth, không phải Bearer
                "offset": "0",
                "file_size": str(size),
            },
            data=f,
            timeout=900,
        )
    d = _json(r)
    if not d.get("success", True):
        raise RuntimeError(f"Upload không thành công: {d}")


def get_status(page, video_id):
    r = requests.get(
        f"{_graph()}/{video_id}",
        params={"fields": "status", "access_token": page["token"]},
        timeout=30,
    )
    return _json(r).get("status", {})


GRAPH_ERR = "Facebook báo lỗi"  # tiền tố của lỗi do Graph API trả về (khác lỗi HTTP/mạng)
_no_extras = set()  # tham số tuỳ chọn Facebook đã từ chối trong lượt chạy này


def finish(page, video_id, description, mode, publish_ts=None, title=""):
    data = {
        "access_token": page["token"],
        "video_id": video_id,
        "upload_phase": "finish",
        "video_state": {"published": "PUBLISHED", "draft": "DRAFT", "scheduled": "SCHEDULED"}[mode],
        "description": description,
    }
    if mode == "scheduled":
        data["scheduled_publish_time"] = str(int(publish_ts))
    extras = {}
    if config.FB_SEND_TITLE and title and "title" not in _no_extras:
        extras["title"] = title[:100]
    if config.FB_AI_LABEL and "is_ai_generated" not in _no_extras:
        extras["is_ai_generated"] = "true"  # tự khai báo nội dung AI, đúng yêu cầu gắn nhãn của Meta
    url = f"{_graph()}/{page['id']}/video_reels"
    try:
        return _json(requests.post(url, data={**data, **extras}, timeout=60))
    except RuntimeError as e:
        # chỉ thử lại khi lỗi đúng là do tham số tuỳ chọn (không thử lại mù, tránh đăng trùng)
        # Chỉ thử lại khi Graph API trả lỗi đã phân tích được VÀ nêu đúng tên tham số tuỳ chọn.
        # Lỗi kiểu "HTTP 504: <html>..." không được thử lại: yêu cầu đầu có thể đã được nhận.
        msg = str(e)
        bad = [k for k in extras if re.search(rf"\b{k}\b", msg)] if msg.startswith(GRAPH_ERR) else []
        if not bad:
            raise
        _no_extras.update(bad)
        log(f"    Facebook không nhận tham số {bad}, đăng lại không kèm các tham số này")
        rest = {k: v for k, v in extras.items() if k not in bad}
        return _json(requests.post(url, data={**data, **rest}, timeout=60))


def upload_cover(page, video_id, cover_path):
    """Thử đặt ảnh bìa (khung hình có tiêu đề). Facebook từ chối thì bỏ qua cho cả lượt chạy."""
    if not config.FB_UPLOAD_COVER or "cover" in _no_extras or not Path(cover_path).exists():
        return False
    try:
        with open(cover_path, "rb") as f:
            _json(requests.post(
                f"{_graph()}/{video_id}/thumbnails",
                data={"access_token": page["token"], "is_preferred": "true"},
                files={"source": ("cover.jpg", f, "image/jpeg")},
                timeout=120,
            ))
        return True
    except Exception as e:  # noqa: BLE001
        _no_extras.add("cover")
        log(f"    (Facebook không nhận ảnh bìa qua API: {str(e)[:120]}; bỏ qua bước này)")
        return False


def wait_processing(page, video_id, timeout=600):
    t0, last = time.time(), None
    while time.time() - t0 < timeout:
        st = get_status(page, video_id)
        vs = st.get("video_status")
        for phase in ("uploading_phase", "processing_phase", "publishing_phase"):
            err = (st.get(phase) or {}).get("error")
            if err:
                raise RuntimeError(f"{phase}: {err.get('message', err)}")
        if vs != last:
            log(f"    [{page['key']}] trạng thái: {vs}")
            last = vs
        if vs in ("ready", "published") or (st.get("publishing_phase") or {}).get("status") == "complete":
            return st
        if vs in ("error", "upload_failed", "expired"):
            raise RuntimeError(f"Video lỗi trên Facebook: {json.dumps(st, ensure_ascii=False)[:400]}")
        time.sleep(10)
    log(f"    [{page['key']}] Facebook vẫn đang xử lý; video sẽ tự lên khi xong")
    return None


# ---------------- Sổ lịch sử đăng (giữ lại khi đã xoá thư mục video) ----------------
def _ledger_path():
    return config.OUTPUT_DIR / "fb_history.json"


def load_ledger():
    p = _ledger_path()
    return read_json(p) if p.exists() else {}


def save_ledger(ledger):
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _ledger_path().with_suffix(".tmp")
    write_json(tmp, ledger)
    tmp.replace(_ledger_path())


def ledger_update(folder_name, page_key, rec, title=""):
    ledger = load_ledger()
    entry = ledger.setdefault(folder_name, {"title": title, "pages": {}})
    if title:
        entry["title"] = title
    entry["pages"][page_key] = rec
    save_ledger(ledger)


def sync_ledger():
    """Đưa facebook.json của các thư mục cũ vào sổ lịch sử (để xoá thư mục vẫn không mất dữ liệu)."""
    if not config.OUTPUT_DIR.exists():
        return
    ledger, changed = load_ledger(), False
    for d in config.OUTPUT_DIR.iterdir():
        if not d.is_dir() or d.name.startswith(".") or not (d / "facebook.json").exists():
            continue
        recs = _load_records(d)
        entry = ledger.setdefault(d.name, {"title": "", "pages": {}})
        for k, r in recs.items():
            if k not in entry["pages"]:
                if r.get("comment_pending") and "comment_text" not in r and (d / "comment.txt").exists():
                    r["comment_text"] = (d / "comment.txt").read_text(encoding="utf-8").strip()
                entry["pages"][k] = r
                changed = True
    if changed:
        save_ledger(ledger)


# ---------------- Bình luận đầu tiên (chứa link) ----------------
MAX_COMMENT_ATTEMPTS = 8


def comment_text(workdir, page):
    """comment.txt trong thư mục video (nếu có) ưu tiên hơn first_comment của trang."""
    p = Path(workdir) / "comment.txt"
    if p.exists() and p.read_text(encoding="utf-8").strip():
        return p.read_text(encoding="utf-8").strip()
    return (page.get("first_comment") or "").strip()


class CommentBlocked(RuntimeError):
    """Facebook từ chối hẳn (spam/thiếu quyền): thử lại cũng vô ích."""


def post_comment(page, video_id, text, tries=1, wait=30):
    """Đăng bình luận bằng tên Trang. Cần quyền pages_manage_engagement."""
    last = None
    for i in range(tries):
        try:
            r = requests.post(
                f"{_graph()}/{video_id}/comments",
                data={"message": text, "access_token": page["token"]},
                timeout=60,
            )
            return _json(r).get("id")
        except RuntimeError as e:
            msg = str(e)
            low = msg.lower()
            if "(#200)" in msg or "permission" in low or "pages_manage_engagement" in low:
                raise CommentBlocked(
                    f"{msg} -> Token THIẾU quyền pages_manage_engagement. Tạo token mới có quyền này "
                    "rồi chạy lại: python scripts/fb_token.py <token>"
                ) from None
            if "(#368)" in msg or "abusive" in low or "spam" in low or "blocked" in low:
                raise CommentBlocked(
                    f"{msg} -> Facebook chặn bình luận này (thường do link rút gọn/link bán hàng bị coi là spam). "
                    "Thử dùng link đầy đủ thay cho link rút gọn, hoặc bớt đăng link liên tục"
                ) from None
            last = e
            if i < tries - 1:
                time.sleep(wait)  # video vừa đăng có thể chưa nhận bình luận ngay
    raise last


def _try_comment(page, rec, text, tries=1):
    """Thử bình luận, ghi kết quả vào rec. Trả về True nếu thành công."""
    rec["comment_attempts"] = rec.get("comment_attempts", 0) + 1
    try:
        rec["comment_id"] = post_comment(page, rec["video_id"], text, tries=tries)
        for k in ("comment_pending", "comment_error"):
            rec.pop(k, None)
        return True
    except CommentBlocked as e:
        rec["comment_error"] = str(e)[:400]
        if "spam" in str(e).lower() or "chặn" in str(e) or rec["comment_attempts"] >= MAX_COMMENT_ATTEMPTS:
            rec.pop("comment_pending", None)  # dừng hẳn; sửa xong dùng: python -m app.post --retry-comments
        return False
    except Exception as e:  # noqa: BLE001
        rec["comment_error"] = str(e)[:400]
        if rec["comment_attempts"] >= MAX_COMMENT_ATTEMPTS:
            rec.pop("comment_pending", None)
            rec["comment_error"] += f" (bỏ cuộc sau {MAX_COMMENT_ATTEMPTS} lần)"
        return False


def process_pending_comments(pages):
    """Bình luận cho các bài đã lên mà chưa có bình luận (chạy nền: scripts/autocomment.sh)."""
    sync_ledger()
    by_key = {p["key"]: p for p in pages}
    ledger = load_ledger()
    done = 0
    for folder, entry in ledger.items():
        changed = False
        for key, rec in entry.get("pages", {}).items():
            page = by_key.get(key)
            if not page or not rec.get("comment_pending"):
                continue
            if rec.get("scheduled_for") and rec["scheduled_for"] > time.time() - 120:
                continue  # chưa tới giờ đăng
            if rec.get("mode") == "draft":
                continue  # nháp: chỉ bình luận được sau khi bạn tự bấm đăng
            text = rec.get("comment_text") or (page.get("first_comment") or "").strip()
            if not text:
                rec.pop("comment_pending", None)
                changed = True
                continue
            ok = _try_comment(page, rec, text)
            changed = True
            if ok:
                done += 1
                log(f"  [{key}] đã bình luận link cho {folder}")
            else:
                log(f"  [{key}] bình luận lỗi ({folder}): {rec.get('comment_error')}")
        if changed:
            save_ledger(ledger)
    if done:  # im lặng khi không có gì để làm, để log chạy nền không phình to
        log(f"Đã bình luận {done} bài")
    return done


def retry_failed_comments(pages):
    """Cho các bình luận đã dừng vì lỗi được thử lại (sau khi bạn đã sửa token/link)."""
    sync_ledger()
    keys = {p["key"] for p in pages}
    ledger, n = load_ledger(), 0
    for entry in ledger.values():
        for key, rec in entry.get("pages", {}).items():
            if key in keys and rec.get("comment_error") and not rec.get("comment_id") and rec.get("comment_text"):
                rec["comment_pending"], rec["comment_attempts"] = True, 0
                n += 1
    save_ledger(ledger)
    log(f"Đã đặt lại {n} bình luận để thử lại")
    return n


def comment_status(pages, verify=False, limit=30):
    """In tình trạng bình luận của các bài gần đây; verify=True hỏi lại Facebook xem bình luận còn/bị ẩn."""
    sync_ledger()
    by_key = {p["key"]: p for p in pages}
    rows = []
    for folder, entry in load_ledger().items():
        for key, rec in entry.get("pages", {}).items():
            if key in by_key:
                rows.append((rec.get("time", 0), folder, key, rec, entry.get("title", "")))
    rows.sort(reverse=True)
    if not rows:
        print("Chưa có bài nào trong lịch sử đăng.")
        return
    for _, folder, key, rec, title in rows[:limit]:
        name = (title or folder)[:45]
        if rec.get("comment_id"):
            st = f"ĐÃ BÌNH LUẬN (id {rec['comment_id']})"
            if verify:
                try:
                    r = requests.get(
                        f"{_graph()}/{rec['comment_id']}",
                        params={"fields": "message,is_hidden,permalink_url",
                                "access_token": by_key[key]["token"]},
                        timeout=30,
                    )
                    c = _json(r)
                    st += " -> BỊ ẨN (Facebook coi là spam)" if c.get("is_hidden") else " -> đang hiển thị"
                    if c.get("permalink_url"):
                        st += f"\n        {c['permalink_url']}"
                except Exception as e:  # noqa: BLE001
                    st += f" -> KHÔNG CÒN trên Facebook ({str(e)[:100]})"
        elif rec.get("comment_pending"):
            st = f"ĐANG CHỜ (đã thử {rec.get('comment_attempts', 0)} lần)"
            if rec.get("comment_error"):
                st += f"\n        lỗi gần nhất: {rec['comment_error'][:300]}"
        elif rec.get("comment_error"):
            st = f"DỪNG: {rec['comment_error'][:300]}"
        else:
            st = "không đặt bình luận (first_comment trống)"
        print(f"[{key}] {name}\n    video: {rec.get('url', '')}\n    {st}")


# ---------------- Trạng thái theo từng trang ----------------
def _state_path():
    return config.OUTPUT_DIR / "fb_state.json"


def _load_state():
    p = _state_path()
    st = read_json(p) if p.exists() else {}
    if "posts" in st and isinstance(st.get("posts"), list):  # định dạng cũ (1 trang)
        st = {"default": st}
    return st


def _save_state(state):
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_json(_state_path(), state)


def _page_state(state, page):
    return state.setdefault(page["key"], {"last_slot": 0, "posts": []})


@contextmanager
def state_lock(timeout=60):
    """Khoá liên tiến trình cho fb_state.json: đọc - kiểm tra - ghi lịch phải là một bước nguyên tử,
    nếu không lệnh chính và tác vụ chạy nền có thể cùng nhận một mốc giờ."""
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = config.OUTPUT_DIR / ".fb_state.lock"
    deadline = time.monotonic() + timeout
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            try:
                if time.time() - path.stat().st_mtime > 120:  # khoá bỏ lại do tiến trình chết
                    path.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > deadline:
                raise QueueLater("fb_state.json đang bị tiến trình khác giữ quá lâu") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def reserve(page, mode, seed=0):
    """Nguyên tử: kiểm tra giới hạn, chọn mốc giờ, GHI NGAY vào lịch. Trả về (giờ hẹn hoặc None, dấu thời gian).
    Ghi trước khi tải lên để hai tiến trình không bao giờ nhận cùng một mốc."""
    with state_lock():
        state = _load_state()
        ps = _page_state(state, page)
        _check_daily_limit(ps, page)
        publish_ts = None
        if mode == "scheduled":
            publish_ts = _next_slot(ps, page, seed)
        elif mode == "published" and config.FB_SPREAD_PUBLISHED:
            _check_publish_now(ps, page)
        stamp = time.time()
        ps["posts"] = [t for t in ps["posts"] if t > stamp - 86400] + [stamp]
        if mode != "draft":
            ps["slots"] = [t for t in ps.get("slots", []) if t > stamp - 3 * 86400] + [publish_ts or stamp]
        if publish_ts:
            ps["last_slot"] = publish_ts
        _save_state(state)
    return publish_ts, stamp


def release(page, publish_ts, stamp):
    """Trả lại mốc đã giữ khi chắc chắn Facebook CHƯA nhận bài (lỗi trước bước finish)."""
    with state_lock():
        state = _load_state()
        ps = _page_state(state, page)
        for key, val in (("posts", stamp), ("slots", publish_ts or stamp)):
            if val in ps.get(key, []):
                ps[key].remove(val)
        _save_state(state)


def _check_daily_limit(ps, page):
    """Giới hạn số lần TẢI LÊN qua API trong 24h (Meta cho tối đa 30)."""
    recent = [t for t in ps["posts"] if t > time.time() - 86400]
    if len(recent) >= page["daily_limit"]:
        raise QueueLater(f"đã tải lên {len(recent)} video trong 24h (giới hạn {page['daily_limit']})")


def _day_grid(page, day):
    """Các mốc giờ đăng trong 1 ngày, chia đều trong khung giờ của trang."""
    if page.get("post_times"):  # giờ đăng cố định do người dùng chọn
        grid = [datetime(day.year, day.month, day.day, h, m).timestamp() for h, m in page["post_times"]]
        # khoảng cách nhỏ nhất giữa hai mốc liên tiếp, TÍNH CẢ vòng qua nửa đêm (mốc cuối hôm nay -> mốc đầu ngày mai)
        gaps = [b - a for a, b in zip(grid, grid[1:])] + [86400 - (grid[-1] - grid[0])]
        return grid, min(gaps)
    h0, h1 = page["post_hours"]
    n = max(1, page["posts_per_day"])
    step = (h1 - h0) * 3600 / n
    start = datetime(day.year, day.month, day.day, h0).timestamp()
    return [start + step * (i + 0.5) for i in range(n)], step


def clamp_slot(t, earliest, day):
    """Giữ slot trong đúng ngày `day` và không sớm hơn `earliest` (slot gốc đã thoả cả hai,
    nên khoảng [max(earliest, đầu ngày), cuối ngày] không rỗng)."""
    start = datetime(day.year, day.month, day.day).timestamp()
    end = datetime(day.year, day.month, day.day, 23, 59, 59).timestamp()
    return int(min(max(t, earliest, start), end))


def _next_slot(ps, page, seed=0):
    """Mốc hẹn giờ trống gần nhất: mỗi ngày tối đa posts_per_day bài, rải đều trong khung giờ,
    ngày nào đủ bài thì sang ngày sau (Facebook cho hẹn trước tối đa khoảng 30 ngày)."""
    import random
    from datetime import timedelta

    now = time.time()
    earliest = now + 20 * 60  # Facebook yêu cầu hẹn giờ cách hiện tại ít nhất ~10 phút
    taken = [t for t in ps.get("slots", []) if t > now - 86400]
    rnd = random.Random(seed or int(now))
    day0 = datetime.fromtimestamp(earliest).date()
    for d in range(0, 28):
        day = day0 + timedelta(days=d)
        grid, step = _day_grid(page, day)
        same_day = [t for t in taken if datetime.fromtimestamp(t).date() == day]
        if len(same_day) >= page["posts_per_day"]:
            continue
        for t in grid:
            if t < earliest or any(abs(t - x) < step * 0.5 for x in same_day):
                continue
            jitter = rnd.uniform(-0.15, 0.15) * min(step, 3600)  # lệch vài phút, không đúng giờ tròn
            return clamp_slot(t + jitter, earliest, day)
    raise QueueLater("lịch hẹn giờ đã kín 28 ngày tới")


def open_publish_windows(grid, slots, now, window=45 * 60):
    """Các mốc giờ đang mở: đã tới giờ, chưa trễ quá `window`, và chưa có bài nào đăng kể từ mốc đó."""
    return [t for t in grid if 0 <= now - t <= window and not any(x >= t for x in slots)]


def _check_publish_now(ps, page):
    """Chế độ đăng ngay: chỉ đăng trong khung giờ, đủ số bài/ngày và cách bài trước đủ xa; nếu không thì để hàng chờ."""
    now = datetime.now()
    if page.get("post_times"):  # chỉ đăng quanh các giờ đã chọn (trễ tối đa 45 phút), mỗi mốc 1 bài
        from datetime import timedelta

        grid = _day_grid(page, now.date() - timedelta(days=1))[0] + _day_grid(page, now.date())[0]
        if not open_publish_windows(grid, ps.get("slots", []), time.time()):
            nxt = ", ".join(f"{h:02d}:{m:02d}" for h, m in page["post_times"])
            raise QueueLater(f"chưa tới giờ đăng ({nxt}) hoặc mốc giờ này đã có bài")
    else:
        h0, h1 = page["post_hours"]
        if not (h0 <= now.hour < h1):
            raise QueueLater(f"ngoài khung giờ đăng {h0}h-{h1}h")
    today = [t for t in ps.get("slots", []) if datetime.fromtimestamp(t).date() == now.date()]
    if len(today) >= page["posts_per_day"]:
        raise QueueLater(f"hôm nay đã đủ {page['posts_per_day']} bài")
    _, step = _day_grid(page, now.date())
    last = max(ps.get("slots", [0]) or [0])
    if time.time() - last < step * 0.8:
        raise QueueLater(f"cách bài trước chưa đủ {int(step * 0.8 / 60)} phút")


def _load_records(workdir):
    p = Path(workdir) / "facebook.json"
    if not p.exists():
        return {}
    rec = read_json(p)
    if "video_id" in rec:  # định dạng cũ (1 trang)
        rec = {"default": rec}
    return rec


# ---------------- Hàm chính ----------------
def find_video(workdir):
    vids = [p for p in Path(workdir).glob("*.mp4") if p.name != "video_noaudio.mp4"]
    if not vids:
        raise RuntimeError(f"Không thấy file mp4 trong {workdir}")
    return max(vids, key=lambda p: p.stat().st_mtime)


_HASHTAG = re.compile(r"#[\w]+", re.UNICODE)
_LINK = re.compile(r"https?://|\bwww\.|\b[\w-]+\.(?:vn|com|net|org|io|me)/", re.I)
_warned = set()


def limit_hashtags(text, limit):
    """Giữ tối đa `limit` hashtag đầu tiên (không trùng), xoá phần dư. Meta: không quá 5 hashtag."""
    seen = []

    def keep(m):
        tag = m.group(0).lower()
        if tag in seen:
            return ""
        if len(seen) >= limit:
            return ""
        seen.append(tag)
        return m.group(0)

    out = _HASHTAG.sub(keep, text)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return "\n".join(line.rstrip() for line in out.split("\n")).strip()


def has_link(text):
    return bool(_LINK.search(text or ""))


def build_description(workdir, page):
    cap = Path(workdir) / "caption.txt"
    if cap.exists():
        text = cap.read_text(encoding="utf-8").strip()
    else:
        sp = Path(workdir) / "script.json"
        text = read_json(sp).get("title", "") if sp.exists() else ""
    if page.get("caption_suffix"):
        # hashtag sát nội dung của video được giữ trước; hashtag chung của trang bị cắt nếu vượt 5
        text = f"{text}\n\n{page['caption_suffix']}"
    if has_link(text) and page["key"] not in _warned:
        _warned.add(page["key"])
        log(f"  [{page['key']}] LƯU Ý: caption có link. Meta cho biết caption không có link được phân phối tốt hơn "
            "(bỏ link khỏi caption_suffix trong pages.json nếu ưu tiên lượt xem)")
    return limit_hashtags(text, config.MAX_HASHTAGS)


def reel_title(workdir):
    sp = Path(workdir) / "script.json"
    if not sp.exists():
        return ""
    sc = read_json(sp)
    return (sc.get("seo_title") or sc.get("title") or "").strip()


def post_to_page(workdir, page, mode=None, force=False):
    workdir = Path(workdir)
    mode = mode or page["mode"]
    records = _load_records(workdir)
    rec_old = records.get(page["key"])
    if rec_old and not force:
        if rec_old.get("status") == "done":
            log(f"  [{page['key']}] đã đăng trước đó (video_id {rec_old.get('video_id')}); bỏ qua")
        else:
            log(f"  [{page['key']}] lần trước lỗi giữa chừng (video_id {rec_old.get('video_id')}). "
                "Kiểm tra trên Business Suite, nếu chưa có bài thì đăng lại với --force")
        return rec_old

    video = find_video(workdir)
    publish_ts, stamp = reserve(page, mode, seed=zlib.crc32(workdir.name.encode()))
    when = f" lúc {datetime.fromtimestamp(publish_ts):%H:%M %d/%m}" if publish_ts else ""
    log(f"  [{page['key']}] đăng {mode}{when} lên '{page['name']}'")

    try:
        video_id, upload_url = start_session(page)
        # ghi ngay khi có video_id: lỗi giữa chừng vẫn biết để không đăng trùng
        records[page["key"]] = {"video_id": video_id, "mode": mode, "status": "uploading", "time": time.time()}
        write_json(workdir / "facebook.json", records)
        upload_bytes(page, upload_url, video)
    except BaseException:
        release(page, publish_ts, stamp)  # chưa gửi lệnh đăng: trả lại mốc giờ
        raise
    # Từ đây KHÔNG trả lại mốc giờ nữa: nếu finish lỗi mạng, Facebook vẫn có thể đã nhận bài.
    finish(page, video_id, build_description(workdir, page), mode, publish_ts, reel_title(workdir))
    records[page["key"]].update(status="finished", scheduled_for=publish_ts)
    write_json(workdir / "facebook.json", records)
    try:
        wait_processing(page, video_id)
    except requests.RequestException as e:  # mất mạng lúc chờ: bài đã được nhận, không coi là lỗi
        log(f"    [{page['key']}] không kiểm tra được trạng thái xử lý ({str(e)[:80]}); bài đã gửi xong")
    upload_cover(page, video_id, workdir / "cover.jpg")

    rec = {
        "video_id": video_id, "mode": mode, "status": "done", "page": page["name"],
        "scheduled_for": publish_ts, "time": time.time(),
        "url": f"https://www.facebook.com/reel/{video_id}",
    }
    text = comment_text(workdir, page)
    if text:
        rec["comment_text"] = text  # lưu lại để thư mục video có xoá vẫn bình luận được
        rec["comment_pending"] = True
        if mode == "published":
            if _try_comment(page, rec, text, tries=3):
                log(f"  [{page['key']}] đã bình luận link")
            elif rec.get("comment_pending"):
                log(f"  [{page['key']}] chưa bình luận được ({rec.get('comment_error', '')[:150]}); "
                    "autocomment sẽ tự thử lại")
            else:
                log(f"  [{page['key']}] KHÔNG bình luận được: {rec.get('comment_error')}")
        else:
            log(f"  [{page['key']}] bình luận link sẽ tự đăng khi bài lên "
                "(cần bật 1 lần: bash scripts/autocomment.sh install)")
    records[page["key"]] = rec
    write_json(workdir / "facebook.json", records)
    title = ""
    if (workdir / "script.json").exists():
        title = read_json(workdir / "script.json").get("title", "")
    ledger_update(workdir.name, page["key"], rec, title)
    log(f"  [{page['key']}] XONG: {rec['url']}")
    return rec


def _lock(workdir):
    """Khoá thư mục khi đang đăng, tránh 2 tiến trình (lệnh chính + chạy nền) đăng trùng."""
    p = Path(workdir) / ".posting.lock"
    try:
        if p.exists() and time.time() - p.stat().st_mtime > 7200:
            p.unlink()  # khoá cũ bị bỏ lại do lỗi
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
        return p
    except FileExistsError:
        return None


def save_targets(workdir, selector):
    """Ghi lại video này cần đăng lên trang nào, để hàng chờ chạy nền đăng tiếp."""
    write_json(Path(workdir) / "targets.json", {"pages": selector or "all"})


def post_folder(workdir, pages="all", mode=None, force=False):
    """Đăng 1 video lên nhiều trang. Trang nào chưa tới lượt thì để hàng chờ (errors ghi 'HÀNG CHỜ')."""
    chosen = resolve_pages(pages) if isinstance(pages, (str, type(None))) else pages
    lock = _lock(workdir)
    if not lock:
        log(f"  {Path(workdir).name} đang được tiến trình khác đăng, bỏ qua")
        return {}, {p["key"]: "HÀNG CHỜ: đang được đăng ở tiến trình khác" for p in chosen}
    results, errors = {}, {}
    try:
        log(f"Đăng {find_video(workdir).name} lên {len(chosen)} fanpage")
        for page in chosen:
            try:
                results[page["key"]] = post_to_page(workdir, page, mode, force)
            except QueueLater as e:
                errors[page["key"]] = f"HÀNG CHỜ: {e}"
                log(f"  [{page['key']}] để hàng chờ ({e}); sẽ tự đăng sau")
            except Exception as e:  # noqa: BLE001
                errors[page["key"]] = str(e)
                log(f"  [{page['key']}] LỖI: {e}")
    finally:
        lock.unlink(missing_ok=True)
    real_errors = {k: v for k, v in errors.items() if not v.startswith("HÀNG CHỜ")}
    if real_errors and not results and len(real_errors) == len(errors):
        raise RuntimeError(f"Không đăng được trang nào: {real_errors}")
    return results, errors


def _can_post_now(page):
    ps = _page_state(_load_state(), page)
    try:
        _check_daily_limit(ps, page)
        if page["mode"] == "scheduled":
            _next_slot(ps, page)
        elif page["mode"] == "published" and config.FB_SPREAD_PUBLISHED:
            _check_publish_now(ps, page)
        return True
    except QueueLater:
        return False


def process_queue():
    """Đăng tiếp các video đang chờ (có targets.json, chưa đăng đủ). Chạy nền qua scripts/autocomment.sh."""
    from app.clean import auto_clean

    if not config.OUTPUT_DIR.exists():
        return 0
    posted = 0
    for d in sorted(config.OUTPUT_DIR.iterdir()):
        if not d.is_dir() or d.name.startswith(".") or not (d / "targets.json").exists():
            continue
        if not any(p.name != "video_noaudio.mp4" for p in d.glob("*.mp4")):
            continue
        selector = read_json(d / "targets.json").get("pages", "all")
        try:
            pages = resolve_pages(selector)
        except SystemExit as e:
            log(f"  {d.name}: {e}")
            continue
        done = _load_records(d)
        # trang đã có bản ghi dở dang ("uploading"/"finished") cần người xem lại, không tự thử để tránh đăng trùng
        todo = [p for p in pages if p["key"] not in done]
        if not todo:
            auto_clean(d, [p["key"] for p in pages])
            continue
        ready = [p for p in todo if _can_post_now(p)]  # chưa tới lượt thì bỏ qua im lặng, log không phình
        if not ready:
            continue
        res, err = post_folder(d, ready)
        posted += len(res)
        if res:
            auto_clean(d, [p["key"] for p in pages])
    return posted
