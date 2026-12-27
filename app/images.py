"""Sinh ảnh cho từng cảnh. Thử lần lượt IMAGE_PROVIDERS, rồi chuẩn hoá về khung dọc."""
import base64
import io
import time
import urllib.parse

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import config
from app.utils import log, retry

_last_pollinations_call = 0.0
_warned_pk = False


class QuotaError(RuntimeError):
    """Hết lượt miễn phí: bỏ qua provider này cho các ảnh còn lại."""


def _cloudflare(prompt, seed):
    if not (config.CF_ACCOUNT_ID and config.CF_API_TOKEN):
        raise RuntimeError("thiếu CF_ACCOUNT_ID / CF_API_TOKEN")
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{config.CF_ACCOUNT_ID}"
        f"/ai/run/{config.CF_IMAGE_MODEL}"
    )
    r = requests.post(
        url,
        headers={"Authorization": f"Bearer {config.CF_API_TOKEN}"},
        # flux-1-schnell trên Cloudflare chỉ nhận prompt + steps (không có seed)
        json={"prompt": prompt[:2000], "steps": config.CF_STEPS},
        timeout=120,
    )
    if r.status_code == 429 or (r.status_code >= 400 and "neuron" in r.text.lower()):
        raise QuotaError("Cloudflare hết 10.000 neurons miễn phí hôm nay")
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    if r.headers.get("content-type", "").startswith("image/"):
        return r.content
    return base64.b64decode(r.json()["result"]["image"])


def _pollinations(prompt, seed):
    global _last_pollinations_call, _warned_pk
    # tài khoản free xử lý tuần tự, giãn cách để tránh 429
    wait = 6 - (time.time() - _last_pollinations_call)
    if wait > 0:
        time.sleep(wait)
    _last_pollinations_call = time.time()
    params = {
        "model": config.POLLINATIONS_MODEL,
        "width": config.WIDTH,
        "height": config.HEIGHT,
        "seed": seed,
        "nologo": "true",
    }
    headers = {}
    key = config.POLLINATIONS_API_KEY or ""
    if key.startswith("pk_"):
        if not _warned_pk:
            log("  POLLINATIONS_API_KEY là publishable key (pk_): bỏ qua, chạy không key. Hãy tạo Secret key (sk_)")
            _warned_pk = True
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    url = "https://gen.pollinations.ai/image/" + urllib.parse.quote(prompt[:1500], safe="")
    r = requests.get(url, params=params, headers=headers, timeout=180)
    if r.status_code == 402 or (r.status_code in (401, 403) and "budget" in r.text.lower()):
        raise QuotaError("Pollinations hết Pollen/ngân sách key")
    if r.status_code == 429:
        raise RuntimeError("Pollinations giới hạn tốc độ (429)")
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    return r.content


def _placeholder(prompt, seed, text=""):
    """Ảnh dự phòng (gradient + chữ) để pipeline không bao giờ dừng giữa chừng."""
    import random

    rnd = random.Random(seed)
    w, h = config.WIDTH, config.HEIGHT
    c1 = tuple(rnd.randint(20, 120) for _ in range(3))
    c2 = tuple(rnd.randint(120, 230) for _ in range(3))
    import numpy as np

    t = np.linspace(0, 1, h)[:, None, None]
    grad = (np.array(c1) * (1 - t) + np.array(c2) * t).astype("uint8")
    img = Image.fromarray(np.repeat(grad, w, axis=1), "RGB")
    if text:
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("Arial.ttf", 56)
        except OSError:
            try:
                font = ImageFont.load_default(size=56)
            except TypeError:
                font = ImageFont.load_default()
        d.text((w // 2, h // 3), text[:40], fill="white", font=font, anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _pixabay(prompt, seed, query="", narration="", topic=""):
    """Ảnh chụp thật miễn phí từ Pixabay theo từ khoá (dùng chung PIXABAY_API_KEY với video).
    query có thể là danh sách từ khoá; ảnh được Gemini chấm có khớp lời thoại không."""
    from app import vision

    if not config.PIXABAY_API_KEY:
        raise RuntimeError("thiếu PIXABAY_API_KEY")
    queries = query if isinstance(query, list) else [query or " ".join(prompt.replace(",", " ").split()[:4])]
    checked = 0
    for q in [x for x in queries if x]:
        params = {"key": config.PIXABAY_API_KEY, "q": q[:100], "image_type": "photo",
                  "orientation": "vertical", "safesearch": "true", "per_page": 20, "min_height": 1200}
        r = requests.get("https://pixabay.com/api/", params=params, timeout=30)
        if r.status_code == 429:
            raise RuntimeError("Pixabay giới hạn tốc độ (429)")
        if r.status_code != 200:
            raise RuntimeError(f"Pixabay HTTP {r.status_code}: {r.text[:150]}")
        hits = r.json().get("hits", [])
        start = seed % max(1, min(len(hits), 3))  # đổi ảnh giữa các cảnh cùng từ khoá
        for hit in (hits[start:] + hits[:start])[:2]:
            if checked >= 4:
                break
            checked += 1
            img = requests.get(hit["largeImageURL"], timeout=60)
            img.raise_for_status()
            if vision.acceptable(img.content, narration, topic, f"ảnh '{q}'", desc=", ".join(queries)):
                return img.content
    raise RuntimeError(f"không có ảnh Pixabay khớp nội dung cho {queries}")


PROVIDERS = {"cloudflare": _cloudflare, "pollinations": _pollinations, "pixabay": _pixabay}
_disabled = set()


def to_vertical(raw_bytes, out_path):
    """Đưa ảnh về đúng WIDTHxHEIGHT. Ảnh vuông/ngang: nền mờ + ảnh chính ở giữa."""
    W, H = config.WIDTH, config.HEIGHT
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    ratio, target = img.width / img.height, W / H
    if abs(ratio - target) < 0.08:
        out = img.resize((W, H), Image.LANCZOS)
    else:
        bg_scale = max(W / img.width, H / img.height)
        bg = img.resize((int(img.width * bg_scale) + 1, int(img.height * bg_scale) + 1), Image.LANCZOS)
        left, top = (bg.width - W) // 2, (bg.height - H) // 2
        bg = bg.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(40))
        bg = Image.eval(bg, lambda v: int(v * 0.6))
        fg_scale = min(W / img.width, H / img.height)
        fg = img.resize((int(img.width * fg_scale), int(img.height * fg_scale)), Image.LANCZOS)
        bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
        out = bg
    out.save(out_path, "JPEG", quality=92)


def _call(fn, *args, tries=2, delay=5, label=""):
    """Thử lại khi lỗi tạm thời; hết quota thì báo ngay, không thử lại vô ích."""
    for i in range(tries):
        try:
            return fn(*args)
        except QuotaError:
            raise
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            log(f"  {label} lỗi ({str(e)[:120]}); thử lại sau {delay}s")
            time.sleep(delay)


def generate_image(prompt, out_path, seed, label="", query="", narration="", topic=""):
    full_prompt = f"{prompt}, {config.IMAGE_STYLE}"
    for name in config.IMAGE_PROVIDERS:
        if name in _disabled:
            continue
        try:
            if name == "placeholder":
                raw = _placeholder(full_prompt, seed, label)
            else:
                if name == "pixabay":  # ảnh thật: tìm theo từ khoá ngắn, không dùng prompt dài
                    raw = _call(_pixabay, prompt, seed, query, narration, topic, label=name)
                else:
                    raw = _call(PROVIDERS[name], full_prompt, seed, label=name)
            to_vertical(raw, out_path)
            return name
        except QuotaError as e:
            log(f"  {e} -> chuyển provider khác")
            _disabled.add(name)
        except Exception as e:  # noqa: BLE001
            log(f"  ảnh qua {name} lỗi: {e}")
    raise RuntimeError("Không sinh được ảnh (thêm 'placeholder' vào IMAGE_PROVIDERS để luôn có ảnh)")
