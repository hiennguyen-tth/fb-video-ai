"""Kiểm chứng bất biến bằng kiểm thử dựa trên tính chất (Hypothesis): mỗi test phát biểu một mệnh đề
"với MỌI đầu vào hợp lệ thì..." và máy sinh hàng trăm-nghìn đầu vào ngẫu nhiên để tìm phản ví dụ.
Phần chứng minh bằng lời nằm trong CHUNG-MINH.md; số mệnh đề ở đây khớp với số trong tài liệu đó."""
import importlib.util
import json
import os
import re
from datetime import datetime
from pathlib import Path

from hypothesis import assume, given, settings
from hypothesis import strategies as st

import config
from app import facebook as fb
from app import llm, motion, subtitles, textnorm, topics
from app.main import scene_frames

# Chạy kỹ hơn: HYP_EXAMPLES=5000 python -m pytest tests/test_properties.py -q
settings.register_profile("repo", max_examples=int(os.environ.get("HYP_EXAMPLES", "300")), deadline=None)
settings.load_profile("repo")

VI = "aăâbcdđeêghiklmnoôơpqrstuưvxyáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ"
word = st.text(alphabet=VI, min_size=1, max_size=7)
sentence = st.lists(st.tuples(word, st.sampled_from(["", "", "", ",", ".", "?"])), min_size=1, max_size=40).map(
    lambda ws: " ".join(w + p for w, p in ws))


# ---------- M1. Phụ đề: phân hoạch câu và phân hoạch thời gian ----------
@given(sentence, st.floats(0, 600), st.floats(0.2, 30), st.integers(1, 8))
def test_M1_subtitle_lines_partition_text_and_time(text, start, dur, max_words):
    ev = subtitles.split_display(text, start, start + dur, max_words)
    assert " ".join(line for _, _, line in ev) == " ".join(text.split())  # không mất, không thêm, đúng thứ tự
    assert ev[0][0] == start and abs(ev[-1][1] - (start + dur)) < 1e-6
    for (a0, a1, _), (b0, _, _) in zip(ev, ev[1:]):
        assert a1 == b0  # liền nhau: không hở, không chồng
    assert all(a <= b for a, b, _ in ev)
    assert all(len(line.split()) <= max_words + 3 for _, _, line in ev)  # chặn trên độ dài dòng


# ---------- M2. Karaoke: tổng thời lượng các từ đúng bằng thời lượng dòng ----------
@given(st.lists(word, min_size=1, max_size=12), st.integers(1, 3000))
def test_M2_karaoke_durations_sum_exactly_and_never_negative(words, total):
    d = subtitles.karaoke_durations(words, total)
    assert len(d) == len(words) and sum(d) == total and min(d) >= 0
    if total >= 4 * len(words) and max(map(len, words)) <= 7:
        assert min(d) >= 1  # đủ thời gian thì từ nào cũng có phần của mình


# ---------- M3. Khớp hình - tiếng ----------
@given(st.lists(st.integers(1, 48000 * 20), min_size=1, max_size=12),
       st.sampled_from([16000, 22050, 24000, 44100, 48000]), st.sampled_from([24, 25, 30, 60]))
def test_M3_audio_video_stay_in_sync(samples, sr, fps):
    total_frames = total_pad = 0
    for n in samples:
        frames, n_pad = scene_frames(n, sr, fps)
        assert n_pad >= n                                # không cắt mất âm thanh
        assert (frames - 1) * sr < n * fps <= frames * sr  # frames = ceil(n*fps/sr): không thừa quá 1 frame
        assert abs(n_pad * fps - frames * sr) * 2 <= fps  # lệch <= nửa mẫu mỗi cảnh
        total_frames += frames
        total_pad += n_pad
    drift = abs(total_pad / sr - total_frames / fps)
    assert drift <= len(samples) / (2 * sr) + 1e-9        # cả video lệch <= n/2 mẫu (< 0,4 ms với 12 cảnh)
    if sr % fps == 0:
        assert total_pad * fps == total_frames * sr       # 48000/30, 24000/30...: lệch đúng bằng 0


# ---------- M4. Cú máy: phân hoạch [0,1] và khung cắt nằm trong ảnh ----------
@given(st.integers(15, 30 * 20), st.sampled_from([24, 30, 60]), st.sampled_from(sorted(motion.MOVES)),
       st.integers(0, 10 ** 6), st.floats(0, 1), st.sampled_from([0, 0.5, 1.0, 2.0, 3.0, 5.0]))
def test_M4_shots_partition_scene_and_crop_stays_inside_image(span, fps, first, seed, prog, shot_seconds):
    old = config.SHOT_SECONDS
    config.SHOT_SECONDS = shot_seconds
    try:
        shots = motion.plan_shots(span, fps, first, seed)
    finally:
        config.SHOT_SECONDS = old
    assert 1 <= len(shots) <= 4
    assert shots[0][0] == 0 and shots[-1][1] == 1
    assert all(a[1] == b[0] for a, b in zip(shots, shots[1:])) and all(a < b for a, b, _ in shots)
    if len(shots) > 1:
        assert span / fps / len(shots) >= 1.6  # không có cú máy ngắn hơn 1,6 giây
    move, local = motion._shot_at(shots, prog)
    assert 0 <= local <= 1 + 1e-9
    for sw, sh in [(1080, 1920), (540, 960), (720, 1280)]:
        left, top, vw, vh = motion.crop_rect(sw, sh, move, local)
        assert -1e-6 <= left and left + vw <= sw + 1e-6 and -1e-6 <= top and top + vh <= sh + 1e-6
        assert 0 < vw <= sw and 0 < vh <= sh
        assert abs(vw / vh - sw / sh) < 1e-9  # không méo hình


# ---------- M5. Lịch đăng ----------
times_st = st.lists(st.tuples(st.integers(0, 23), st.integers(0, 59)), min_size=1, max_size=6, unique=True).map(sorted)


def _page(ppd, hours, post_times):
    return {"key": "p", "posts_per_day": len(post_times) or ppd, "post_hours": hours, "post_times": post_times}


@given(st.integers(1, 8), st.tuples(st.integers(0, 12), st.integers(13, 24)), st.one_of(st.just([]), times_st),
       st.lists(st.integers(0, 6 * 3600), min_size=1, max_size=40), st.integers(1, 10 ** 6),
       st.integers(0, 86399))
def test_M5_schedule_never_overfills_a_day_or_collides(ppd, hours, post_times, advances, seed, start_offset):
    if post_times:  # các giờ đăng cách nhau tối thiểu 10 phút (điều kiện sử dụng)
        mins = [h * 60 + m for h, m in post_times]
        assume(all(b - a >= 10 for a, b in zip(mins, mins[1:])) and mins[0] + 1440 - mins[-1] >= 10)
    page = _page(ppd, hours, post_times)
    clock = [datetime(2027, 3, 1).timestamp() + start_offset]
    ps = {"slots": []}
    real = fb.time.time
    fb.time.time = lambda: clock[0]
    try:
        for i, adv in enumerate(advances):
            clock[0] += adv  # thời gian trôi giữa các lần hẹn (0 đến 6 giờ)
            try:
                t = fb._next_slot(ps, page, seed + i)
            except fb.QueueLater:
                # (d) chỉ từ chối khi lịch 28 ngày tới thật sự kín: 27 ngày trọn vẹn phía sau đều đủ bài
                future = [x for x in ps["slots"] if x > clock[0]]
                assert len(future) >= 27 * page["posts_per_day"]
                break
            assert t >= clock[0] + 20 * 60 - 1                    # (a) luôn cách hiện tại >= 20 phút
            ps["slots"].append(t)
            # mô phỏng đúng cách post_to_page cắt bớt danh sách slot
            ps["slots"] = [x for x in ps["slots"] if x > clock[0] - 3 * 86400]
            per_day = {}
            for x in ps["slots"]:
                per_day.setdefault(datetime.fromtimestamp(x).date(), []).append(x)
            assert max(len(v) for v in per_day.values()) <= page["posts_per_day"]  # (b) không ngày nào quá số bài
            _, step = fb._day_grid(page, datetime.fromtimestamp(t).date())
            others = [x for x in ps["slots"] if x != t]
            # (c) hai bài bất kỳ cách nhau >= 70% khoảng cách nhỏ nhất giữa hai mốc giờ (kể cả qua nửa đêm)
            assert ps["slots"].count(t) == 1 and all(abs(x - t) >= 0.7 * step - 2 for x in others)
    finally:
        fb.time.time = real


@given(st.lists(st.integers(0, 3 * 3600), min_size=1, max_size=80), st.integers(1, 30))
def test_M6_rolling_24h_upload_count_never_exceeds_limit(gaps, limit):
    page = {"key": "p", "daily_limit": limit}
    now, posts, real = [1_800_000_000.0], [], fb.time.time
    fb.time.time = lambda: now[0]
    try:
        for g in gaps:
            now[0] += g
            ps = {"posts": [t for t in posts if t > now[0] - 86400]}
            try:
                fb._check_daily_limit(ps, page)
            except fb.QueueLater:
                continue
            posts.append(now[0])
            assert sum(1 for t in posts if t > now[0] - 86400) <= limit
    finally:
        fb.time.time = real


# ---------- M7. Hashtag ----------
tag = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=8).map(lambda s: "#" + s)
caption = st.lists(st.one_of(word, tag, st.just("\n")), min_size=0, max_size=40).map(" ".join)


@given(caption, st.integers(0, 8))
def test_M7_limit_hashtags_bounded_unique_idempotent_and_keeps_other_words(text, limit):
    out = fb.limit_hashtags(text, limit)
    tags = re.findall(r"#\w+", out)
    assert len(tags) <= limit and len({t.lower() for t in tags}) == len(tags)
    assert tags == _first_unique(re.findall(r"#\w+", text), limit)   # giữ đúng các hashtag đầu tiên, đúng thứ tự
    assert fb.limit_hashtags(out, limit) == out                       # áp dụng lần hai không đổi gì
    assert [w for w in out.split() if not w.startswith("#")] == [w for w in text.split() if not w.startswith("#")]


def _first_unique(tags, limit):
    seen, out = set(), []
    for t in tags:
        if t.lower() not in seen and len(out) < limit:
            seen.add(t.lower())
            out.append(t)
    return out


@given(st.lists(st.text(max_size=12), max_size=20))
def test_M7b_clean_hashtags_at_most_five_unique_wellformed(raw):
    out = llm.clean_hashtags(raw)
    assert len(out) <= 5 and len({t.lower() for t in out}) == len(out)
    assert all(re.fullmatch(r"#\w{2,}", t) for t in out)


# ---------- M8. Đọc số thành chữ: song ánh với phép đọc ngược ----------
_D = {w: i for i, w in enumerate(textnorm.DIGITS)}
_D.update({"mốt": 1, "lăm": 5})
_G = {"nghìn": 10 ** 3, "triệu": 10 ** 6, "tỷ": 10 ** 9}


def _parse_three(ws):
    n, i = 0, 0
    if len(ws) >= 2 and ws[1] == "trăm":
        n, i = _D[ws[0]] * 100, 2
    rest = ws[i:]
    if not rest:
        return n
    if rest[0] == "linh":
        assert i == 2 and len(rest) == 2, "'linh' chỉ đứng sau 'trăm' và trước 1 chữ số"
        return n + _D[rest[1]]
    assert not (i == 2 and len(rest) == 1 and rest[0] != "mười"), "thiếu 'linh' (ví dụ 101 phải là 'một trăm linh một')"
    if rest[0] == "mười":
        return n + 10 + (_D[rest[1]] if len(rest) > 1 else 0)
    if len(rest) >= 2 and rest[1] == "mươi":
        return n + _D[rest[0]] * 10 + (_D[rest[2]] if len(rest) > 2 else 0)
    return n + _D[rest[0]]


def parse_vi(text):
    """Phép đọc ngược độc lập (viết riêng cho test): chữ -> số."""
    if text == "không":
        return 0
    ws, total, cur = text.split(), 0, []
    i = 0
    while i < len(ws):
        w = ws[i]
        if w in _G:
            mult = _G[w]
            if w in ("nghìn", "triệu") and i + 1 < len(ws) and ws[i + 1] == "tỷ":  # "nghìn tỷ", "triệu tỷ"
                mult *= 10 ** 9
                i += 1
            total += _parse_three(cur) * mult
            cur = []
        else:
            cur.append(w)
        i += 1
    return total + (_parse_three(cur) if cur else 0)


GOLDEN = {
    0: "không", 5: "năm", 10: "mười", 11: "mười một", 15: "mười lăm", 21: "hai mươi mốt", 24: "hai mươi bốn",
    25: "hai mươi lăm", 50: "năm mươi", 101: "một trăm linh một", 105: "một trăm linh năm", 110: "một trăm mười",
    115: "một trăm mười lăm", 1000: "một nghìn", 1001: "một nghìn không trăm linh một",
    1010: "một nghìn không trăm mười", 2025: "hai nghìn không trăm hai mươi lăm", 10500: "mười nghìn năm trăm",
    1000000: "một triệu", 1200034: "một triệu hai trăm nghìn không trăm ba mươi bốn", 3000000000: "ba tỷ",
}


def test_M8_read_int_matches_known_readings_and_roundtrips_exhaustively_to_one_million():
    for n, text in GOLDEN.items():
        assert textnorm.read_int(n) == text
    seen = {}
    for n in range(0, 1_000_001):
        text = textnorm.read_int(n)
        assert parse_vi(text) == n          # đọc ngược ra đúng số ban đầu
        assert seen.setdefault(text, n) == n  # đơn ánh: hai số khác nhau không bao giờ đọc giống nhau


@given(st.integers(0, 10 ** 18 - 1))
def test_M8b_read_int_roundtrip_up_to_10_pow_18(n):
    assert parse_vi(textnorm.read_int(n)) == n


@given(st.integers(0, 10 ** 30), st.text(alphabet="0123456789", min_size=1, max_size=30))
def test_M8c_number_reading_never_crashes_and_leaves_no_digits(n, digits):
    assert not re.search(r"\d", textnorm.read_int(10 ** 18 + n))  # vượt tầm đọc: đọc từng chữ số, không crash
    for s in (str(n), digits, f"giá {digits} đồng, tăng {n}%"):
        out = textnorm.builtin_normalize(s)
        assert not re.search(r"\d", out)
    if len(digits) > 1 and digits[0] == "0":  # số điện thoại, mã số: đọc từng chữ số, giữ cả số 0 đầu
        assert textnorm.builtin_normalize(digits) == " ".join(textnorm.DIGITS[int(c)] for c in digits)


# ---------- M9. Cổng chất lượng kịch bản ----------
SCENE = {"narration": "Bầu trời có màu xanh vì ánh sáng xanh bị tán xạ nhiều hơn hẳn.", "keyword": "k",
         "visual": "ai", "video_queries": ["sky"], "image_prompt": "sky", "emoji": "☀️"}
score = st.floats(1, 10).map(lambda x: round(x, 1))


@given(st.lists(st.fixed_dictionaries({k: score for k in llm.CRITERIA}), min_size=4, max_size=4), st.integers(0, 3))
def test_M9_quality_gate_terminates_keeps_best_and_rejects_only_weak(score_seq, rewrites):
    calls, judged = [0], []

    def chat(provider, messages, temperature=0.8):
        calls[0] += 1
        if "Chấm từng tiêu chí" in messages[-1]["content"]:
            s = score_seq[len(judged) % len(score_seq)]
            judged.append(sum(s.values()) / len(s))
            return json.dumps({**s, "loi": ["x"]})
        return json.dumps({"title": f"v{calls[0]}", "style": "s", "scenes": [SCENE] * 6, "caption": "c", "hashtags": []})

    old = (llm.chat, config.SCRIPT_MAX_REWRITES)
    llm.chat, config.SCRIPT_MAX_REWRITES = chat, rewrites
    try:
        base = llm.validate_script({"title": "v0", "style": "s", "scenes": [SCENE] * 6, "caption": "c", "hashtags": []}, 6)
        try:
            out = llm.quality_gate("gemini", "t", base, 6)
        except llm.WeakScript:
            out = None
    finally:
        llm.chat, config.SCRIPT_MAX_REWRITES = old
    assert calls[0] <= 1 + 2 * rewrites                    # luôn dừng: tối đa 1 lần chấm + 2 lần gọi mỗi vòng viết lại
    best = max(round(j, 1) for j in judged)
    if out is None:
        assert best < config.SCRIPT_REJECT_SCORE            # chỉ loại khi bản tốt nhất vẫn dưới ngưỡng
    else:
        assert out["quality"]["avg"] == best >= config.SCRIPT_REJECT_SCORE  # giữ đúng bản điểm cao nhất


# ---------- M10. Lọc chủ đề ----------
topic = st.lists(word, min_size=4, max_size=10).map(" ".join)


@given(topic, topic)
def test_M10_similarity_is_symmetric_and_reflexive(a, b):
    assert topics.similar(a, b) == topics.similar(b, a)
    if topics._tokens(a):
        assert topics.similar(a, a)


@given(st.lists(st.fixed_dictionaries({"topic": topic, "to_mo": st.integers(1, 10), "hop_dinh_dang": st.integers(1, 10)}),
                max_size=15), st.lists(topic, max_size=8), st.integers(1, 10))
def test_M10b_picked_topics_are_distinct_new_and_above_threshold(cands, done, count):
    out = topics.pick(cands, done, count)
    assert len(out) <= count
    score_of = {}
    for c in cands:
        score_of.setdefault(" ".join(c["topic"].split()), []).append(min(c["to_mo"], c["hop_dinh_dang"]))
    for i, t in enumerate(out):
        assert max(score_of[t]) >= 7 and not topics.format_risk(t)
        assert not any(topics.similar(t, d) for d in done)
        assert not any(topics.similar(t, o) for o in out[:i])


# ---------- M11. Cập nhật .env: luỹ đẳng và không đụng tới khoá lạ ----------
_spec = importlib.util.spec_from_file_location("upgrade_env", Path(__file__).parent.parent / "scripts" / "upgrade_env.py")
upgrade_env = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(upgrade_env)
KEYS = sorted(set(upgrade_env.RECOMMENDED) | set(upgrade_env.ADD_IF_MISSING) | upgrade_env.REMOVE
              | set(upgrade_env.REPLACE_IF)) + ["GEMINI_API_KEY", "FB_PAGE_TOKEN", "VOICE", "CF_API_TOKEN"]
env_value = st.one_of(st.text(alphabet="abcXYZ0123456789._-: ", max_size=12),
                      st.sampled_from(["vixtts", "macsay", "vieneu", "true", "off", "folder"]))
env_line = st.one_of(
    st.tuples(st.sampled_from(["", "export "]), st.sampled_from(KEYS), env_value).map(lambda t: f"{t[0]}{t[1]}={t[2]}"),
    st.text(alphabet="abc #", max_size=10).map(lambda s: "# " + s), st.just(""))


@given(st.lists(env_line, max_size=25))
def test_M11_env_upgrade_is_idempotent_and_preserves_foreign_lines(lines):
    text = "\n".join(lines) + "\n"
    new, _ = upgrade_env.upgrade(text)
    assert upgrade_env.upgrade(new) == (new, [])
    def key_of(line):
        return line.split("=", 1)[0].strip().removeprefix("export ").strip()

    managed = set(upgrade_env.RECOMMENDED) | upgrade_env.REMOVE | set(upgrade_env.REPLACE_IF)
    assign = [l for l in lines if "=" in l and not l.strip().startswith("#")]
    new_lines = new.splitlines()
    assert all(l in new_lines for l in assign if key_of(l) not in managed)  # key/token và dòng lạ còn nguyên văn
    assert not any(key_of(l) in upgrade_env.REMOVE for l in new_lines if "=" in l and not l.startswith("#"))
    for l in assign:  # lựa chọn hợp lệ của người dùng (macsay, off...) không bị đổi
        k, v = key_of(l), l.split("=", 1)[1].strip().lower()
        if k in upgrade_env.REPLACE_IF and v != upgrade_env.REPLACE_IF[k][0]:
            assert l in new_lines
    # mỗi khoá khuyến nghị chỉ còn đúng một giá trị hiệu lực (không thêm dòng ghi đè dòng "export")
    for k, (val, _) in upgrade_env.RECOMMENDED.items():
        vals = [l.split("=", 1)[1] for l in new_lines if "=" in l and not l.startswith("#") and key_of(l) == k]
        assert all(v == val for v in vals)


# ---------- M12. Đăng ngay: mỗi mốc giờ tối đa một bài ----------
@given(st.lists(st.integers(0, 86400), min_size=1, max_size=6, unique=True).map(sorted),
       st.lists(st.integers(1, 1800), min_size=1, max_size=120))
def test_M12_each_publish_window_is_used_at_most_once(grid_offsets, ticks):
    base = 1_800_000_000
    grid = [base + g for g in grid_offsets]
    now, slots = base - 600, []
    for dt in ticks:  # tác vụ chạy nền thức dậy sau mỗi dt giây và thử đăng
        now += dt
        if fb.open_publish_windows(grid, slots, now):
            slots.append(now)
    for i, t in enumerate(grid):
        nxt = grid[i + 1] if i + 1 < len(grid) else float("inf")
        assert sum(1 for x in slots if t <= x < nxt) <= 1       # giữa hai mốc liên tiếp có tối đa 1 bài
    assert all(any(0 <= x - t <= 45 * 60 for t in grid) for x in slots)  # bài nào cũng nằm trong cửa sổ 45 phút
