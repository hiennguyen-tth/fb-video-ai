"""Tìm & tải video thật (stock) miễn phí từ Pixabay để xen kẽ với ảnh AI.

Pixabay License cho phép dùng thương mại, không cần ghi nguồn. Key miễn phí: https://pixabay.com/api/docs/
Kết quả tìm kiếm được cache 24h theo yêu cầu của Pixabay.
"""
import hashlib
import json
import time

import requests

import config
from app.utils import log, run

_CACHE_DIR = config.OUTPUT_DIR / ".pixabay_cache"


def _search(query):
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = _CACHE_DIR / (hashlib.md5(query.lower().encode()).hexdigest() + ".json")
    if cache.exists() and time.time() - cache.stat().st_mtime < 86400:
        return json.loads(cache.read_text())
    r = requests.get(
        "https://pixabay.com/api/videos/",
        params={"key": config.PIXABAY_API_KEY, "q": query[:100], "per_page": 20, "safesearch": "true"},
        timeout=30,
    )
    if r.status_code == 429:
        raise RuntimeError("Pixabay giới hạn tốc độ (100 lượt/phút)")
    if r.status_code != 200:
        raise RuntimeError(f"Pixabay HTTP {r.status_code}: {r.text[:150]}")
    data = r.json()
    cache.write_text(json.dumps(data))
    return data


def _ranked(hits, min_dur, used_ids):
    """Xếp hạng clip: ưu tiên clip dọc, đủ dài, nhiều lượt thích, chưa dùng trong video này."""
    out = []
    for h in hits:
        if h.get("id") in used_ids:
            continue
        for tier in ("large", "medium"):
            v = (h.get("videos") or {}).get(tier) or {}
            if not v.get("url") or not v.get("width"):
                continue
            w, hgt = v["width"], v["height"]
            if min(w, hgt) < 720 or max(w, hgt) > 2200:  # bỏ clip quá nhỏ hoặc 4K nặng
                continue
            sc = (3 if hgt > w else 0) + (2 if h.get("duration", 0) >= min_dur else 0) + min(h.get("likes", 0), 500) / 500
            out.append((sc, h, v))
            break
    out.sort(key=lambda x: -x[0])
    return [(h, v) for _, h, v in out]


def _download_normalize(v, out_path):
    raw = out_path.with_suffix(".raw.mp4")
    with requests.get(v["url"], stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(raw, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
    W, H, fps = config.WIDTH, config.HEIGHT, config.FPS
    # phủ kín khung dọc (cắt 2 bên nếu clip ngang), đồng bộ fps
    run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(raw),
        "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={fps},format=yuv420p",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(out_path),
    ])
    raw.unlink(missing_ok=True)


def fetch_clip(queries, out_path, min_dur, used_ids, narration="", topic="", max_tries=4):
    """Thử lần lượt các từ khoá; mỗi clip tải về được Gemini chấm có khớp lời thoại không.
    Trả về id clip đạt, hoặc None (khi đó cảnh sẽ dùng ảnh AI)."""
    from app import vision

    if isinstance(queries, str):
        queries = [queries]
    queries = [q for q in queries if q]
    if not (config.PIXABAY_API_KEY and queries):
        return None
    tried = 0
    for q in queries:
        hits = _search(q).get("hits", [])
        for hit, v in _ranked(hits, min_dur, used_ids)[:2]:  # mỗi từ khoá thử tối đa 2 clip
            if tried >= max_tries:
                return None
            tried += 1
            _download_normalize(v, out_path)
            if vision.acceptable(vision.frame_from_video(out_path), narration, topic, f"clip '{q}'",
                                 desc=", ".join(queries)):
                log(f"    video thật: '{q}' (Pixabay #{hit['id']}, {hit.get('duration', '?')}s)")
                return hit["id"]
            out_path.unlink(missing_ok=True)
            used_ids.add(hit["id"])
    return None


def scene_uses_video(index, n_scenes, scene=None):
    mode = config.VISUAL_MODE
    if mode == "video":
        return True
    if mode == "mixed":
        return index % 2 == 1  # cảnh 2, 4, 6... dùng video thật
    if mode == "auto":  # AI biên kịch tự chọn: cảnh có thứ quay được ngoài đời thì dùng video thật
        return (scene or {}).get("visual") == "stock"
    return False
