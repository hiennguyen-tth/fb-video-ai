"""Kiểm tra phần dựng hình: phụ đề nằm trong vùng an toàn, nhịp đổi góc máy."""
import config
from app import motion, subtitles


def test_subtitles_short_lines_and_cover_whole_sentence():
    text = "Thật ra ánh nắng gồm đủ mọi màu, và ánh sáng xanh bị tán xạ nhiều hơn hẳn các màu khác."
    ev = subtitles.split_display(text, 2.0, 8.0, 4)
    assert all(len(line.split()) <= 6 for _, _, line in ev)
    assert " ".join(line for _, _, line in ev) == text
    assert ev[0][0] == 2.0 and abs(ev[-1][1] - 8.0) < 1e-6
    assert all(a[1] == b[0] for a, b in zip(ev, ev[1:]))  # không hở, không chồng


def test_ass_respects_reels_safe_zones_and_first_frame_title(tmp_path):
    p = tmp_path / "s.ass"
    subtitles.build_ass([(0, 2, "xin chào các bạn")], p, title="Bí mật bầu trời", title_end=3,
                        keywords=[(4.0, 6.0, "tán xạ")])
    txt = p.read_text(encoding="utf-8")
    sub = next(l for l in txt.splitlines() if l.startswith("Style: Sub"))
    title = next(l for l in txt.splitlines() if l.startswith("Style: Title"))
    assert int(sub.split(",")[21]) >= int(config.HEIGHT * 0.35)   # phụ đề cách đáy >= 35%
    assert int(title.split(",")[21]) >= int(config.HEIGHT * 0.14)  # tiêu đề cách đỉnh >= 14%
    t = next(l for l in txt.splitlines() if ",Title,," in l)
    assert t.startswith("Dialogue: 1,0:00:00.00") and "fad(0," in t and "BÍ MẬT BẦU TRỜI" in t
    assert any(",Key,," in l and "TÁN XẠ" in l for l in txt.splitlines())


def test_shots_change_camera_about_every_three_seconds(monkeypatch):
    monkeypatch.setattr(config, "SHOT_SECONDS", 3.0)
    shots = motion.plan_shots(span_frames=6 * 30, fps=30, first_move="zoom_in", seed=1)
    assert len(shots) == 2 and shots[0][0] == 0 and shots[-1][1] == 1
    assert shots[1][2][0][0] >= 1.2  # cú thứ hai là cận cảnh
    assert len(motion.plan_shots(9 * 30, 30, "zoom_in", 1)) == 3
    assert len(motion.plan_shots(2 * 30, 30, "zoom_in", 1)) == 1  # cảnh ngắn không cắt vụn
    move, local = motion._shot_at(shots, 0.75)
    assert move == shots[1][2] and abs(local - 0.5) < 1e-6


def test_shots_can_be_disabled(monkeypatch):
    monkeypatch.setattr(config, "SHOT_SECONDS", 0)
    assert len(motion.plan_shots(300, 30, "zoom_in", 1)) == 1
