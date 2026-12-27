"""Kiểm thử đột biến: cố ý cài TỪNG lỗi một vào bản sao của code; bộ test PHẢI phát hiện (fail).
Đây là cách kiểm tra chính bộ test: test nào không bắt được lỗi cài vào thì test đó vô dụng.

  python tests/tools/mutation_check.py        # mất vài phút
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parents[2]
TMP = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp()) / "repo"
ENV = {**os.environ, "HYP_EXAMPLES": os.environ.get("HYP_EXAMPLES", "1500")}
MUT = [
 ("M1 phụ đề: bỏ sót từ cuối", "app/subtitles.py", "    if cur:\n        groups.append(cur)\n", "    if len(cur) > 1:\n        groups.append(cur)\n", "test_M1"),
 ("M2 karaoke: làm tròn từng từ riêng lẻ", "app/subtitles.py", "bound = (2 * total_cs * acc + wsum) // (2 * wsum)", "bound = prev + max(1, round(total_cs * wt / wsum))", "test_M2"),
 ("M3 khớp tiếng: làm tròn xuống số frame", "app/main.py", "frames = max(1, -(-n_samples * fps // sr))", "frames = max(1, n_samples * fps // sr)", "test_M3"),
 ("M4 khung cắt: bỏ kẹp tâm", "app/motion.py", "cx = min(max((x0 + (x1 - x0) * e) * sw, vw / 2), sw - vw / 2)", "cx = (x0 + (x1 - x0) * e) * sw + vw * 0.2", "test_M4"),
 ("M4 cú máy: cho phép cú máy cực ngắn", "app/motion.py", "if sec / n < 1.6:", "if False:", "test_M4"),
 ("M5 lịch: bỏ cả 2 lớp chặn số bài trong ngày", "app/facebook.py", "        if len(same_day) >= page[\"posts_per_day\"]:\n            continue\n        for t in grid:", "        for t in grid:", "test_M5 or midnight", ("return clamp_slot(t + jitter, earliest, day)", "return int(max(earliest, t + jitter))")),
 ("M5 lịch: bỏ kiểm tra trùng giờ", "app/facebook.py", "if t < earliest or any(abs(t - x) < step * 0.5 for x in same_day):", "if t < earliest:", "test_M5"),
 ("M5 lịch: cho hẹn sát giờ hiện tại", "app/facebook.py", "earliest = now + 20 * 60  # Facebook", "earliest = now + 60  # Facebook", "test_M5"),
 ("M6 giới hạn ngày: lệch 1", "app/facebook.py", "if len(recent) >= page[\"daily_limit\"]:", "if len(recent) > page[\"daily_limit\"]:", "test_M6"),
 ("M7 hashtag: lệch 1", "app/facebook.py", "if len(seen) >= limit:", "if len(seen) > limit:", "test_M7"),
 ("M8 đọc số: thiếu 'linh'", "app/textnorm.py", 'out.append("linh")', 'pass', "test_M8"),
 ("M8 đọc số: bỏ đọc từng chữ số cho số có 0 đứng đầu", "app/textnorm.py", "if len(s) > MAX_DIGITS or (len(s) > 1 and s.startswith(\"0\")):", "if False:", "test_M8c"),
 ("M8 đọc số: bỏ chặn số vượt 10^18", "app/textnorm.py", "    if abs(n) >= 10 ** MAX_DIGITS:", "    if False:", "test_M8c"),
 ("M9 cổng chất lượng: nhận bản viết lại dù điểm thấp hơn", "app/llm.py", "if q2[\"avg\"] >= q[\"avg\"]:", "if True:", "test_M9"),
 ("M9 cổng chất lượng: không loại kịch bản yếu", "app/llm.py", "if q[\"avg\"] < config.SCRIPT_REJECT_SCORE:", "if False:", "test_M9"),
 ("M10 chủ đề: không lọc trùng với chủ đề cũ", "app/topics.py", "if any(similar(t, d) for d in done) or any(similar(t, o) for o in out):", "if any(similar(t, o) for o in out):", "test_M10b"),
 ("M11 .env: ghi đè cả key bí mật", "scripts/upgrade_env.py", "        out.append(line)\n    missing", "        out.append(line.split('=')[0] + '=') if 'KEY' in line else out.append(line)\n    missing", "test_M11"),
 ("M5 lịch: bỏ khoảng cách vòng qua nửa đêm", "app/facebook.py", " + [86400 - (grid[-1] - grid[0])]\n        return grid, min(gaps)", "\n        return grid, (min(gaps) if gaps else 6 * 3600)", "test_M5"),
 ("M12 đăng ngay: cho dùng lại mốc giờ", "app/facebook.py", "and not any(x >= t for x in slots)]", "]", "test_M12"),
 ("Đăng: thử lại finish với mọi lỗi có chữ 'title'", "app/facebook.py", "if msg.startswith(GRAPH_ERR) else []", "if True else []", "test_finish_never_retries"),
 ("Đăng: so khớp tên tham số lỏng lẻo", "app/facebook.py", 're.search(rf"\\b{k}\\b", msg)', "k in msg", "test_finish_does_not_treat_entitlement"),
 ("Đăng: trả lại mốc giờ cả khi finish lỗi", "app/facebook.py", "    finish(page, video_id, build_description(workdir, page), mode, publish_ts, reel_title(workdir))\n    records", "    try:\n        finish(page, video_id, build_description(workdir, page), mode, publish_ts, reel_title(workdir))\n    except BaseException:\n        release(page, publish_ts, stamp)\n        raise\n    records", "test_failed_upload_releases"),
 ("Đăng: không trả mốc giờ khi upload lỗi", "app/facebook.py", "        release(page, publish_ts, stamp)  # chưa gửi lệnh đăng: trả lại mốc giờ\n", "", "test_failed_upload_releases"),
 ("Đăng: bỏ khoá khi giữ mốc giờ", "app/facebook.py", "    with state_lock():\n        state = _load_state()\n        ps = _page_state(state, page)\n        _check_daily_limit(ps, page)", "    if True:\n        state = _load_state()\n        ps = _page_state(state, page)\n        _check_daily_limit(ps, page)", "test_concurrent_reservations"),
 ("Dọn dẹp: bỏ xét targets.json", "app/clean.py", "keys = page_keys or target_keys(workdir) or list(recs)", "keys = page_keys or list(recs)", "test_folder_queued_for_second_page"),
 ("Số liệu: reel hỏng làm mù cả lượt", "app/stats.py", "        if not found:  # không chỉ số nào chạy", "        if False:  # không chỉ số nào chạy", "test_stats_probe_retries"),
 ("Chủ đề: không lọc phần tử sai dạng", "app/topics.py", "        if not isinstance(c, dict):", "        if False:", "test_topic_picker_survives"),
]
caught = 0
for name, f, a, b, test, *extra in MUT:
    if TMP.exists():
        shutil.rmtree(TMP)
    shutil.copytree(SRC, TMP, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", ".hypothesis"))
    p = TMP / f; s = p.read_text(encoding="utf-8")
    assert a in s, f"không tìm thấy đoạn cần đột biến: {name}"
    s = s.replace(a, b, 1)
    for a2, b2 in extra:
        assert a2 in s, name
        s = s.replace(a2, b2, 1)
    p.write_text(s, encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "-x", "-k", test, "-p", "no:cacheprovider"], cwd=TMP, capture_output=True, text=True, env=ENV)
    ok = r.returncode != 0
    caught += ok
    print(("BẮT ĐƯỢC " if ok else "LỌT LƯỚI ") + name)
print(f"{caught}/{len(MUT)} đột biến bị phát hiện")
sys.exit(0 if caught == len(MUT) else 1)
