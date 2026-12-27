"""Dùng Gemini "nhìn" ảnh/khung hình để chấm xem có minh hoạ đúng lời thoại không.

Chỉ dùng cho video/ảnh lấy từ kho (Pixabay), vì tìm theo từ khoá hay ra hình lạc đề.
Gemini lỗi/quá tải thì coi như đạt, để không chặn cả video.
"""
import base64
import io
import json
import re
import subprocess

import requests
from PIL import Image

import config
from app.utils import log

PROMPT = """Bạn là biên tập viên hình ảnh cho video ngắn về chủ đề: "{topic}".
Lời thoại của cảnh này: "{narration}"
Chấm điểm 0-10: hình này minh hoạ đúng và rõ ý lời thoại tới mức nào?
- 8-10: thấy ngay chủ thể/hành động đang được nói tới
- 5-7: liên quan nhưng chung chung
- 0-4: lạc đề, gây hiểu nhầm, hoặc có chữ/logo/watermark lớn
Chỉ trả về JSON: {{"score": <số>, "reason": "<lý do ngắn>"}}"""


_disabled = set()  # provider đã hết quota trong lượt chạy này

PROMPT_EN = """You check visuals for a short video. The scene is about: {desc}
Rate 0-10 how clearly this image shows that subject.
8-10: the subject/action is clearly visible. 5-7: related but generic. 0-4: unrelated, misleading, or has big text/logo/watermark.
Reply only JSON: {{"score": <number>, "reason": "<short>"}}"""


def enabled():
    if not config.VISUAL_CHECK:
        return False
    return any(_available(p) for p in config.VISION_PROVIDERS)


def _available(p):
    if p in _disabled:
        return False
    if p == "gemini":
        return bool(config.GEMINI_API_KEY)
    return p == "ollama"


def frame_from_video(path):
    """Lấy 1 khung hình ở giữa clip (JPEG bytes)."""
    out = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-ss", "1.5", "-i", str(path), "-frames:v", "1",
         "-vf", "scale=512:-2", "-f", "image2", "-vcodec", "mjpeg", "-"],
        capture_output=True,
    ).stdout
    return out or None


def _shrink(img_bytes):
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    img.thumbnail((512, 512))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def _parse(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    data = json.loads(m.group(0)) if m else {}
    return float(data.get("score", 0)), str(data.get("reason", ""))[:120]


def _gemini(b64, narration, topic, desc):
    msg = [{
        "role": "user",
        "content": [
            {"type": "text", "text": PROMPT.format(topic=topic[:200], narration=narration[:500])},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ],
    }]
    r = requests.post(
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        headers={"Authorization": f"Bearer {config.GEMINI_API_KEY}"},
        json={"model": config.VISION_MODEL, "messages": msg, "temperature": 0},
        timeout=60,
    )
    if r.status_code == 429 or "quota" in r.text.lower() or "resource_exhausted" in r.text.lower():
        _disabled.add("gemini")
        raise RuntimeError("Gemini hết lượt miễn phí, chuyển sang dự phòng")
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    return _parse(r.json()["choices"][0]["message"]["content"])


def _ollama(b64, narration, topic, desc):
    # model nhỏ chạy máy hiểu tiếng Anh tốt hơn -> chấm theo mô tả tiếng Anh của cảnh
    r = requests.post(
        f"{config.OLLAMA_URL}/api/chat",
        json={
            "model": config.OLLAMA_VISION_MODEL,
            "messages": [{"role": "user", "content": PROMPT_EN.format(desc=desc[:300]), "images": [b64]}],
            "stream": False,
            "keep_alive": 0,  # nhả RAM ngay cho giọng đọc
            "options": {"temperature": 0},
        },
        timeout=180,
    )
    if r.status_code == 404:
        _disabled.add("ollama")
        raise RuntimeError(f"chưa có model {config.OLLAMA_VISION_MODEL}: ollama pull {config.OLLAMA_VISION_MODEL}")
    if r.status_code != 200:
        raise RuntimeError(f"Ollama HTTP {r.status_code}")
    return _parse(r.json()["message"]["content"])


def score(img_bytes, narration, topic, desc=""):
    """Trả về (điểm 0-10, lý do), hoặc None nếu không chấm được."""
    if not enabled() or not img_bytes:
        return None
    b64 = base64.b64encode(_shrink(img_bytes)).decode()
    for p in config.VISION_PROVIDERS:
        if not _available(p):
            continue
        try:
            fn = _gemini if p == "gemini" else _ollama
            return fn(b64, narration, topic, desc or topic)
        except Exception as e:  # noqa: BLE001
            log(f"      (chấm hình qua {p} lỗi: {str(e)[:90]})")
    log("      (không chấm được hình; tạm chấp nhận)")
    return None


def acceptable(img_bytes, narration, topic, label="", desc=""):
    res = score(img_bytes, narration, topic, desc)
    if res is None:
        return True
    s, reason = res
    ok = s >= config.VISUAL_MIN_SCORE
    log(f"      chấm hình {label}: {s:.0f}/10 {'đạt' if ok else 'LOẠI'} ({reason})")
    return ok
