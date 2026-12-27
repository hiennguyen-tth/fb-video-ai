"""Gọi LLM để viết kịch bản. Thử lần lượt các provider trong LLM_PROVIDERS."""
import json
import re

import requests

import config
from app.prompts import build_messages, build_review_messages
from app.utils import log, retry


def _openai_compatible(base_url, api_key, model, messages, temperature):
    r = requests.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"model": model, "messages": messages, "temperature": temperature},
        timeout=config.LLM_TIMEOUT,
    )
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"] or ""


def _ollama(messages, temperature):
    # API gốc của Ollama: keep_alive=0 để nhả RAM ngay cho giọng đọc dùng
    r = requests.post(
        f"{config.OLLAMA_URL}/api/chat",
        json={
            "model": config.OLLAMA_MODEL,
            "messages": messages,
            "stream": False,
            # không dùng "format": một số bản/model Ollama báo 501; JSON được tự tách ở parse_json
            "keep_alive": 0,
            "options": {"temperature": temperature, "num_ctx": 4096},
        },
        timeout=600,
    )
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
    return r.json()["message"]["content"]


def chat(provider, messages, temperature=0.8):
    if provider == "gemini":
        if not config.GEMINI_API_KEY:
            raise RuntimeError("thiếu GEMINI_API_KEY")
        return _openai_compatible(
            "https://generativelanguage.googleapis.com/v1beta/openai",
            config.GEMINI_API_KEY, config.GEMINI_MODEL, messages, temperature,
        )
    if provider == "groq":
        if not config.GROQ_API_KEY:
            raise RuntimeError("thiếu GROQ_API_KEY")
        return _openai_compatible(
            "https://api.groq.com/openai/v1",
            config.GROQ_API_KEY, config.GROQ_MODEL, messages, temperature,
        )
    if provider == "ollama":
        return _ollama(messages, temperature)
    raise RuntimeError(f"provider không hỗ trợ: {provider}")


def parse_json(text):
    text = re.sub(r"```(?:json)?", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("không tìm thấy JSON trong phản hồi")
    return json.loads(text[start : end + 1])


_VI_MARKS = set("àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ")


def diacritic_ratio(text):
    """Tỉ lệ từ có dấu. Tiếng Việt bình thường > 40%; viết không dấu thì gần 0."""
    words = [w for w in text.lower().split() if any(c.isalpha() for c in w)]
    if not words:
        return 1.0
    return sum(1 for w in words if any(c in _VI_MARKS for c in w)) / len(words)


def validate_script(data, scenes_wanted):
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or len(scenes) < 2:
        raise ValueError("thiếu danh sách scenes")
    clean = []
    for s in scenes:
        nar = str(s.get("narration", "")).strip()
        img = str(s.get("image_prompt", "")).strip()
        if nar and img:
            vq = s.get("video_queries") or []
            if isinstance(vq, str):
                vq = [vq]
            vq = [str(q).strip()[:60] for q in vq if str(q).strip()][:4]
            if not vq and s.get("video_query"):
                vq = [str(s["video_query"]).strip()[:60]]
            visual = str(s.get("visual", "")).strip().lower()
            clean.append({
                "narration": nar,
                "image_prompt": img,
                "emoji": str(s.get("emoji", "")).strip()[:4],
                "visual": visual if visual in ("stock", "ai") else "ai",
                "video_queries": vq,
                "video_query": vq[0] if vq else "",
            })
    if len(clean) < max(2, scenes_wanted - 2):
        raise ValueError(f"chỉ có {len(clean)} cảnh hợp lệ")
    ratio = diacritic_ratio(" ".join(s["narration"] for s in clean))
    if ratio < 0.25:  # model viết tiếng Việt không dấu -> giọng đọc sai, loại để viết lại
        raise ValueError(f"kịch bản viết tiếng Việt KHÔNG DẤU (chỉ {ratio:.0%} từ có dấu), yêu cầu viết lại")
    tags = data.get("hashtags") or []
    if isinstance(tags, str):
        tags = tags.split()
    return {
        "title": str(data.get("title", "")).strip()[:80],
        "style": str(data.get("style", "")).strip(),
        "scenes": clean,
        "caption": str(data.get("caption", "")).strip(),
        "hashtags": [t if t.startswith("#") else f"#{t}" for t in map(str, tags)][:8],
    }


def review_script(provider, topic, script, scenes):
    """Lượt biên tập thứ 2: sửa cảnh lạc đề, hook yếu, hình không khớp lời. Lỗi thì giữ bản gốc."""
    log("  Biên tập lại kịch bản (bám chủ đề, hook, hình khớp lời)...")
    body = json.dumps({k: script[k] for k in ("title", "style", "scenes", "caption", "hashtags")},
                      ensure_ascii=False, indent=1)
    try:
        improved = validate_script(parse_json(chat(provider, build_review_messages(topic, body), 0.5)), scenes)
        if len(improved["scenes"]) < len(script["scenes"]) - 1:
            raise ValueError("bản sửa bị mất cảnh")
        return improved
    except Exception as e:  # noqa: BLE001
        log(f"  (bỏ qua bước biên tập: {str(e)[:120]})")
        return script


_exhausted = set()


def generate_script(topic, scenes, seconds):
    messages = build_messages(topic, scenes, seconds)
    errors = []
    for provider in config.LLM_PROVIDERS:
        if provider in _exhausted:
            continue
        try:
            log(f"Viết kịch bản bằng {provider}...")

            def attempt():
                return validate_script(parse_json(chat(provider, messages)), scenes)

            script = retry(attempt, tries=2, label=provider)
            if config.SCRIPT_REVIEW:
                script = review_script(provider, topic, script, scenes)
            script["topic"] = topic
            script["llm"] = provider
            return script
        except Exception as e:  # noqa: BLE001
            errors.append(f"{provider}: {e}")
            low = str(e).lower()
            if "429" in low or "quota" in low or "resource_exhausted" in low:
                _exhausted.add(provider)  # hết lượt free: bỏ qua cho các video còn lại của lượt chạy
                log(f"  {provider} hết lượt miễn phí hôm nay, các video sau dùng provider khác")
            log(f"  {provider} thất bại: {e}")
    raise RuntimeError("Không provider nào viết được kịch bản:\n" + "\n".join(errors))
