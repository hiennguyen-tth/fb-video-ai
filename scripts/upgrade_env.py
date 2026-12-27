"""Cập nhật file .env cũ sang các giá trị khuyến nghị của bản tối ưu lượt xem.

  python scripts/upgrade_env.py            # xem trước sẽ đổi gì
  python scripts/upgrade_env.py --apply    # ghi vào .env (bản cũ lưu thành .env.bak)

Chỉ đụng tới các dòng cấu hình hiển thị/kịch bản/lịch đăng. KHÔNG đụng tới key, token, giọng đọc.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# khoá -> (giá trị mới, lý do)
RECOMMENDED = {
    "DEFAULT_SECONDS": ("32", "video 25-40 giây dễ được xem hết"),
    "DEFAULT_SCENES": ("6", "cảnh ngắn, hình đổi nhanh"),
    "SUB_MAX_WORDS": ("4", "3-4 từ mỗi lần hiện, đọc kịp trên điện thoại"),
    "SUB_FONT_SIZE": ("84", "chữ to hơn"),
    "TRANSITION_SEC": ("0.25", "chuyển cảnh nhanh hơn"),
    "VISUAL_MODE": ("auto", "AI chọn video thật hay ảnh AI cho từng cảnh"),
    "SCRIPT_REVIEW": ("true", "bật cổng chấm điểm kịch bản"),
}
# chỉ đổi khi đang mang đúng giá trị cũ không còn hợp lệ (không đụng lựa chọn hợp lệ của người dùng)
REPLACE_IF = {
    "TTS_ENGINE": ("vixtts", "vieneu", "viXTTS đã bị gỡ khỏi repo"),
    "AUTO_CLEAN": ("true", "folder", "tên giá trị mới"),
}
ADD_IF_MISSING = {
    "SCRIPT_MIN_SCORE": "7", "SCRIPT_REJECT_SCORE": "5.5", "SHOT_SECONDS": "3.0", "KEYWORD_ENABLED": "true",
    "SUB_MARGIN_BOTTOM": "0.37", "TITLE_MARGIN_TOP": "0.15", "FB_POSTS_PER_DAY": "3", "FB_POST_TIMES": "",
    "FB_AI_LABEL": "true", "FB_SEND_TITLE": "true", "FB_UPLOAD_COVER": "true", "MAX_HASHTAGS": "5",
    "MIN_WORDS_SENTENCE": "6",
}
REMOVE = {"VIXTTS_MODEL_DIR", "TTS_DEVICE", "FB_SCHEDULE_INTERVAL_MIN"}


def upgrade(text):
    """Trả về (nội dung mới, danh sách thay đổi)."""
    out, changes, seen = [], [], set()
    for line in text.splitlines():
        stripped = line.strip()
        if "=" not in stripped or stripped.startswith("#"):
            out.append(line)
            continue
        key, val = stripped.split("=", 1)
        key = key.strip()
        prefix = ""
        if key.startswith("export "):  # dòng kiểu "export KEY=..."
            prefix, key = "export ", key[len("export "):].strip()
        seen.add(key)
        if key in REMOVE:
            changes.append(f"xoá  {key} (không còn dùng)")
            continue
        if key in RECOMMENDED and val.strip() != RECOMMENDED[key][0]:
            new, why = RECOMMENDED[key]
            changes.append(f"đổi  {key}: {val.strip() or '(trống)'} -> {new}   ({why})")
            out.append(f"{prefix}{key}={new}")
            continue
        if key in REPLACE_IF and val.strip().lower() == REPLACE_IF[key][0]:
            _, new, why = REPLACE_IF[key]
            changes.append(f"đổi  {key}: {val.strip()} -> {new}   ({why})")
            out.append(f"{prefix}{key}={new}")
            continue
        out.append(line)
    missing = [(k, v) for k, v in ADD_IF_MISSING.items() if k not in seen]
    if missing:
        out += ["", "# ===== Thêm bởi scripts/upgrade_env.py (bản tối ưu lượt xem) ====="]
        for k, v in missing:
            out.append(f"{k}={v}")
            changes.append(f"thêm {k}={v}")
    return "\n".join(out) + "\n", changes


def main():
    env = ROOT / ".env"
    if not env.exists():
        raise SystemExit("Chưa có file .env (cp .env.example .env)")
    new, changes = upgrade(env.read_text(encoding="utf-8"))
    if not changes:
        print(".env đã ở cấu hình khuyến nghị, không cần đổi.")
        return
    print("\n".join(changes))
    if "--apply" in sys.argv:
        shutil.copy2(env, ROOT / ".env.bak")
        env.write_text(new, encoding="utf-8")
        print(f"\nĐã ghi .env ({len(changes)} thay đổi). Bản cũ: .env.bak")
    else:
        print(f"\n{len(changes)} thay đổi. Chạy lại với --apply để ghi.")


if __name__ == "__main__":
    main()
