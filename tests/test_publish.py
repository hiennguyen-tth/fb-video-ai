"""Kiểm tra phần đăng bài: giờ đăng, tham số gửi Facebook, số liệu. Không gọi mạng thật."""
import time
from datetime import datetime

import pytest

import config
from app import facebook as fb
from app import stats


class Resp:
    def __init__(self, data, code=200):
        self._d, self.status_code, self.text = data, code, str(data)

    def json(self):
        return self._d


def page(**kw):
    base = {"key": "p", "name": "P", "id": "1", "token": "t", "mode": "scheduled", "daily_limit": 25,
            "posts_per_day": 3, "post_hours": (7, 22), "post_times": [], "caption_suffix": ""}
    return {**base, **kw}


def test_post_times_parsing():
    assert fb._times("19:30, 11:45,xx,25:00") == [(11, 45), (19, 30)]
    assert fb._times(["21:15", "11:45"]) == [(11, 45), (21, 15)]
    assert fb._times("") == []


def test_fixed_times_fill_days_in_order_and_never_double_book():
    p = page(post_times=[(11, 45), (19, 30), (21, 15)])
    ps = {"slots": []}
    got = []
    for i in range(7):
        t = fb._next_slot(ps, p, seed=i + 1)
        ps["slots"].append(t)
        got.append(datetime.fromtimestamp(t))
    assert got == sorted(got)
    per_day = {}
    for d in got:
        per_day.setdefault(d.date(), []).append(d)
    assert max(len(v) for v in per_day.values()) <= 3
    for d in got:  # lệch tối đa ~9 phút quanh giờ đã chọn
        assert min(abs((d.hour * 60 + d.minute) - (h * 60 + m)) for h, m in p["post_times"]) <= 10


def test_publish_now_waits_for_chosen_time(monkeypatch):
    now = datetime.now()
    far = ((now.hour + 5) % 24, 0)
    with pytest.raises(fb.QueueLater):
        fb._check_publish_now({"slots": []}, page(mode="published", post_times=[far]))


def test_finish_sends_title_and_ai_label(monkeypatch):
    sent = []
    monkeypatch.setattr(fb, "_no_extras", set())
    monkeypatch.setattr(fb.requests, "post", lambda url, data=None, **k: (sent.append(data), Resp({"success": True}))[1])
    fb.finish(page(), "9", "mô tả", "scheduled", 1900000000, "Vì sao trời xanh")
    assert sent[0]["title"] == "Vì sao trời xanh" and sent[0]["is_ai_generated"] == "true"
    assert sent[0]["video_state"] == "SCHEDULED" and sent[0]["scheduled_publish_time"] == "1900000000"


def test_finish_drops_only_the_rejected_optional_param(monkeypatch):
    sent = []
    monkeypatch.setattr(fb, "_no_extras", set())

    def post(url, data=None, **k):
        sent.append(dict(data))
        if "is_ai_generated" in data:
            return Resp({"error": {"message": "(#100) Unknown param is_ai_generated"}}, 400)
        return Resp({"success": True})

    monkeypatch.setattr(fb.requests, "post", post)
    fb.finish(page(), "9", "d", "published", title="T")
    assert len(sent) == 2 and "is_ai_generated" not in sent[1] and sent[1]["title"] == "T"
    fb.finish(page(), "10", "d", "published", title="T")  # lần sau không gửi lại tham số bị từ chối
    assert len(sent) == 3 and "is_ai_generated" not in sent[2]


def test_finish_does_not_retry_on_unrelated_error(monkeypatch):
    calls = []
    monkeypatch.setattr(fb, "_no_extras", set())
    monkeypatch.setattr(fb.requests, "post",
                        lambda url, data=None, **k: (calls.append(1), Resp({"error": {"message": "(#368) blocked"}}, 400))[1])
    with pytest.raises(RuntimeError):
        fb.finish(page(), "9", "d", "published", title="T")
    assert len(calls) == 1


def test_stats_probe_keeps_only_metrics_facebook_accepts(monkeypatch):
    monkeypatch.setattr(stats, "_usable", None)
    good = {"fb_reels_total_plays": 1200, "post_video_avg_time_watched": 9000,
            "post_video_social_actions": {"COMMENT": 3, "SHARE": 2}}

    def get(url, params=None, timeout=0):
        if url.endswith("/video_insights"):
            names = params["metric"].split(",")
            if any(n not in good for n in names):
                return Resp({"error": {"message": "(#100) invalid metric"}}, 400)
            return Resp({"data": [{"name": n, "values": [{"value": good[n]}]} for n in names]})
        return Resp({"length": 30.0})

    monkeypatch.setattr(stats.requests, "get", get)
    m = stats.fetch_reel(page(), "9")
    assert m["plays"] == 1200 and m["engagement"] == 5
    assert m["watched_pct"] == 30.0  # xem trung bình 9s trên video 30s
    assert sorted(stats._usable) == sorted(good)


def test_full_post_flow_sends_seo_title_cover_and_clean_caption(monkeypatch, tmp_path):
    out = tmp_path / "out"
    wd = out / "v1"
    wd.mkdir(parents=True)
    (wd / "clip.mp4").write_bytes(b"x" * 1000)
    (wd / "cover.jpg").write_bytes(b"jpg")
    (wd / "caption.txt").write_text("Vì sao trời xanh? Bạn nghĩ sao?\n\n#khoahoc #bautroi #visao #kienthuc\n", encoding="utf-8")
    (wd / "script.json").write_text('{"title": "Bí mật bầu trời", "seo_title": "Vì sao bầu trời có màu xanh"}', encoding="utf-8")
    monkeypatch.setattr(config, "OUTPUT_DIR", out)
    monkeypatch.setattr(config, "PAGES_FILE", tmp_path / "none.json")
    monkeypatch.setattr(fb, "_no_extras", set())
    monkeypatch.setattr(fb, "_warned", set())
    calls = []

    def post(url, data=None, files=None, headers=None, **k):
        calls.append((url, dict(data) if isinstance(data, dict) else "BYTES", bool(files)))
        if "rupload" in url:
            return Resp({"success": True})
        if url.endswith("/thumbnails"):
            return Resp({"success": True})
        if data.get("upload_phase") == "start":
            return Resp({"video_id": "77", "upload_url": "https://rupload.facebook.com/x/77"})
        return Resp({"success": True})

    monkeypatch.setattr(fb.requests, "post", post)
    monkeypatch.setattr(fb.requests, "get", lambda u, **k: Resp({"status": {"video_status": "ready"}}))
    p = page(caption_suffix="Theo dõi nhé #khoahoc #xuhuong #viral", niche="", first_comment="")
    rec = fb.post_to_page(wd, p)
    assert rec["status"] == "done" and rec["scheduled_for"] > time.time()
    fin = next(d for u, d, _ in calls if isinstance(d, dict) and d.get("upload_phase") == "finish")
    assert fin["title"] == "Vì sao bầu trời có màu xanh" and fin["is_ai_generated"] == "true"
    assert fin["description"].count("#") == 5 and "#viral" not in fin["description"]
    assert any(u.endswith("/77/thumbnails") and has_files for u, _, has_files in calls)
    assert fb.load_ledger()["v1"]["pages"]["p"]["video_id"] == "77"


def test_default_grid_spreads_three_posts_across_the_day():
    p = page(posts_per_day=3, post_hours=(7, 22))
    grid, step = fb._day_grid(p, datetime(2027, 1, 5).date())
    assert [datetime.fromtimestamp(t).strftime("%H:%M") for t in grid] == ["09:30", "14:30", "19:30"]
    assert step == 5 * 3600
