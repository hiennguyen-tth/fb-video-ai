"""Gọi LLM để viết kịch bản. Thử lần lượt các provider trong LLM_PROVIDERS."""
import json
import re

import requests

import config
from app.prompts import build_judge_messages, build_messages, build_rewrite_messages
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


def _clean_keyword(kw):
    kw = re.sub(r"[^\w\s%-]", "", str(kw or ""), flags=re.UNICODE).strip()
    return " ".join(kw.split()[:4])[:28]


def _sentence_case(text):
    """Meta: caption ít chữ in hoa hoạt động tốt hơn -> bỏ kiểu VIẾT HOA CẢ CÂU."""
    letters = [c for c in text if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        return text[:1].upper() + text[1:].lower()
    return text


def clean_hashtags(tags, limit=5):
    """Tối đa 5 hashtag (khuyến nghị của Meta), bỏ trùng, viết liền không dấu cách."""
    out, seen = [], set()
    for t in map(str, tags or []):
        t = "#" + re.sub(r"[^\w]", "", t.lstrip("#"), flags=re.UNICODE)
        if len(t) > 2 and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:limit]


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
                "keyword": _clean_keyword(s.get("keyword", "")),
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
    title = str(data.get("title", "")).strip()[:80]
    return {
        "title": title,
        "seo_title": _sentence_case(str(data.get("seo_title", "") or title).strip())[:100],
        "style": str(data.get("style", "")).strip(),
        "scenes": clean,
        "caption": str(data.get("caption", "")).strip(),
        "hashtags": clean_hashtags(tags),
    }


CRITERIA = ("hook", "cu_the", "mach", "ket", "trung_thuc")


class WeakScript(RuntimeError):
    """Kịch bản vẫn yếu sau khi viết lại: bỏ chủ đề này thay vì đăng một video nhạt."""


def _script_body(script):
    keys = ("title", "seo_title", "style", "scenes", "caption", "hashtags")
    return json.dumps({k: script[k] for k in keys if k in script}, ensure_ascii=False, indent=1)


def judge_script(provider, topic, script):
    """Chấm kịch bản theo 5 tiêu chí. Trả về {"scores", "avg", "min", "issues"} hoặc None nếu không chấm được."""
    try:
        data = parse_json(chat(provider, build_judge_messages(topic, _script_body(script)), 0.1))
        scores = {k: max(1.0, min(10.0, float(data[k]))) for k in CRITERIA}
    except Exception as e:  # noqa: BLE001
        log(f"  (không chấm được kịch bản: {str(e)[:100]})")
        return None
    issues = [str(i).strip() for i in (data.get("loi") or []) if str(i).strip()][:6]
    avg = sum(scores.values()) / len(scores)
    return {"scores": scores, "avg": round(avg, 1), "min": min(scores.values()), "issues": issues}


def _passes(q):
    # điểm trung bình đủ cao VÀ hook không yếu (hook quyết định 3 giây đầu)
    return q["avg"] >= config.SCRIPT_MIN_SCORE and q["scores"]["hook"] >= config.SCRIPT_MIN_SCORE - 1


def quality_gate(provider, topic, script, scenes):
    """Chấm -> nếu chưa đạt thì viết lại theo đúng lỗi được nêu -> chấm lại. Giữ bản điểm cao hơn."""
    q = judge_script(provider, topic, script)
    if q is None:
        return script
    log(f"  Chấm kịch bản: {q['avg']}/10 (hook {q['scores']['hook']:.0f})" + ("" if _passes(q) else " -> viết lại"))
    script["quality"] = q
    for _ in range(config.SCRIPT_MAX_REWRITES):
        if _passes(q):
            break
        try:
            msgs = build_rewrite_messages(topic, _script_body(script), q["issues"], q["scores"],
                                          config.MIN_WORDS_SENTENCE)
            better = validate_script(parse_json(chat(provider, msgs, 0.7)), scenes)
            if len(better["scenes"]) < len(script["scenes"]) - 1:
                raise ValueError("bản viết lại bị mất cảnh")
        except Exception as e:  # noqa: BLE001
            log(f"  (viết lại lỗi: {str(e)[:100]})")
            break
        q2 = judge_script(provider, topic, better)
        if q2 is None:
            break
        log(f"  Bản viết lại: {q2['avg']}/10 (hook {q2['scores']['hook']:.0f})")
        if q2["avg"] >= q["avg"]:
            better["quality"] = q2
            script, q = better, q2
    if q["avg"] < config.SCRIPT_REJECT_SCORE:
        raise WeakScript(f"kịch bản chỉ đạt {q['avg']}/10 sau khi viết lại: {'; '.join(q['issues'][:2])}")
    return script


def ask_json(messages, temperature=0.8):
    """Hỏi LLM và nhận JSON, tự chuyển provider khi lỗi (dùng cho gợi ý chủ đề)."""
    errors = []
    for provider in config.LLM_PROVIDERS:
        if provider in _exhausted:
            continue
        try:
            return parse_json(chat(provider, messages, temperature)), provider
        except Exception as e:  # noqa: BLE001
            errors.append(f"{provider}: {str(e)[:150]}")
            _note_quota(provider, e)
    raise RuntimeError("Không provider nào trả lời được:\n" + "\n".join(errors))


def _note_quota(provider, e):
    low = str(e).lower()
    if "429" in low or "quota" in low or "resource_exhausted" in low:
        _exhausted.add(provider)  # hết lượt free: bỏ qua cho phần còn lại của lượt chạy
        log(f"  {provider} hết lượt miễn phí hôm nay, chuyển provider khác")


_exhausted = set()


def generate_script(topic, scenes, seconds, profile=None):
    messages = build_messages(topic, scenes, seconds, profile, config.MIN_WORDS_SENTENCE)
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
                script = quality_gate(provider, topic, script, scenes)
            script["topic"] = topic
            script["llm"] = provider
            return script
        except WeakScript:
            raise
        except Exception as e:  # noqa: BLE001
            errors.append(f"{provider}: {e}")
            _note_quota(provider, e)
            log(f"  {provider} thất bại: {e}")
    raise RuntimeError("Không provider nào viết được kịch bản:\n" + "\n".join(errors))
