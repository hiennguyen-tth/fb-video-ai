"""Kiểm tra phần nội dung: cổng chất lượng kịch bản, caption, chủ đề."""
import json

import pytest

import config
from app import llm, topics
from app.facebook import has_link, limit_hashtags

SCENE = {"narration": "Bầu trời có màu xanh vì ánh sáng xanh bị tán xạ nhiều hơn hẳn.", "keyword": "tán xạ ánh sáng!!",
         "visual": "stock", "video_queries": ["blue sky"], "image_prompt": "sky", "emoji": "☀️"}


def script(title="Vì sao trời xanh"):
    return {"title": title, "seo_title": "VÌ SAO BẦU TRỜI CÓ MÀU XANH", "style": "s", "scenes": [dict(SCENE)] * 6,
            "caption": "c", "hashtags": ["khoahoc", "#khoahoc", "#Bầu trời", "#a1", "#b2", "#c3", "#d4"]}


def judge(avg, hook=None, issues=("cảnh 2 chung chung",)):
    s = {k: avg for k in llm.CRITERIA}
    if hook is not None:
        s["hook"] = hook
    return json.dumps({**s, "loi": list(issues)})


def test_validate_cleans_hashtags_keyword_and_caps():
    out = llm.validate_script(script(), 6)
    assert out["hashtags"] == ["#khoahoc", "#Bầutrời", "#a1", "#b2", "#c3"]  # tối đa 5, bỏ trùng
    assert out["scenes"][0]["keyword"] == "tán xạ ánh sáng"
    assert out["seo_title"] == "Vì sao bầu trời có màu xanh"  # bỏ VIẾT HOA cả câu


def test_validate_rejects_vietnamese_without_diacritics():
    bad = script()
    bad["scenes"] = [{**SCENE, "narration": "Bau troi co mau xanh vi anh sang xanh bi tan xa nhieu hon"}] * 6
    with pytest.raises(ValueError, match="KHÔNG DẤU"):
        llm.validate_script(bad, 6)


def run_gate(monkeypatch, replies):
    calls = []

    def fake_chat(provider, messages, temperature=0.8):
        calls.append(messages[-1]["content"][:30])
        return replies[len(calls) - 1]

    monkeypatch.setattr(llm, "chat", fake_chat)
    monkeypatch.setattr(config, "LLM_PROVIDERS", ["gemini"])
    monkeypatch.setattr(llm, "_exhausted", set())
    return calls


def test_good_script_passes_without_rewrite(monkeypatch):
    calls = run_gate(monkeypatch, [json.dumps(script()), judge(8)])
    out = llm.generate_script("Vì sao trời xanh", 6, 30)
    assert len(calls) == 2 and out["quality"]["avg"] == 8


def test_weak_hook_triggers_rewrite_and_keeps_better_version(monkeypatch):
    calls = run_gate(monkeypatch, [json.dumps(script("Bản 1")), judge(8, hook=4),
                                   json.dumps(script("Bản 2")), judge(8.5)])
    out = llm.generate_script("Vì sao trời xanh", 6, 30)
    assert len(calls) == 4 and out["title"] == "Bản 2" and out["quality"]["avg"] == 8.5


def test_rewrite_that_scores_lower_is_discarded(monkeypatch):
    run_gate(monkeypatch, [json.dumps(script("Bản 1")), judge(6.5), json.dumps(script("Bản 2")), judge(6)])
    assert llm.generate_script("x", 6, 30)["title"] == "Bản 1"


def test_script_still_weak_after_rewrite_is_rejected(monkeypatch):
    run_gate(monkeypatch, [json.dumps(script()), judge(4), json.dumps(script()), judge(4.5)])
    with pytest.raises(llm.WeakScript):
        llm.generate_script("x", 6, 30)


def test_judge_failure_does_not_block_video(monkeypatch):
    run_gate(monkeypatch, [json.dumps(script()), "không phải json"])
    assert "quality" not in llm.generate_script("x", 6, 30)


def test_caption_keeps_at_most_five_hashtags_and_flags_links():
    text = "Câu hỏi hay?\n\n#a #b #c #d\n\nTheo dõi nhé #a #e #f #g"
    out = limit_hashtags(text, 5)
    assert out.count("#") == 5 and "#f" not in out and out.startswith("Câu hỏi hay?")
    assert has_link("mua tại https://s.shopee.vn/abc") and has_link("shopee.vn/sp")
    assert not has_link("Bạn nghĩ sao về 3.5 triệu?")


def test_topic_filters():
    assert topics.format_risk("Thử săn những món đồ giá tốt nhất")
    assert topics.format_risk("Khám phá hậu trường một buổi livestream")
    assert not topics.format_risk("Vì sao hàng giảm giá sâu vẫn có lãi?")
    assert topics.similar("Vì sao bầu trời có màu xanh", "Tại sao bầu trời lại màu xanh vậy")
    cands = [{"topic": "Tại sao bầu trời lại màu xanh vậy", "to_mo": 9, "hop_dinh_dang": 9},
             {"topic": "Vì sao mèo luôn rơi bằng bốn chân?", "to_mo": 9, "hop_dinh_dang": 8},
             {"topic": "Thử nuôi mèo trong một tuần", "to_mo": 10, "hop_dinh_dang": 10},
             {"topic": "Tổng quan về loài mèo nhà", "to_mo": 4, "hop_dinh_dang": 9}]
    assert topics.pick(cands, ["Vì sao bầu trời có màu xanh"], 5) == ["Vì sao mèo luôn rơi bằng bốn chân?"]


def test_upgrade_env_updates_stale_values_but_never_touches_secrets():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("upgrade_env", Path(__file__).parent.parent / "scripts" / "upgrade_env.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    old = "GEMINI_API_KEY=abc123\n# ghi chú\nSUB_MAX_WORDS=7\nDEFAULT_SECONDS=60\nTTS_ENGINE=vixtts\nVIXTTS_MODEL_DIR=models/viXTTS\nVOICE=Mai Anh\nFB_POSTS_PER_DAY=5\n"
    new, changes = mod.upgrade(old)
    assert "GEMINI_API_KEY=abc123" in new and "VOICE=Mai Anh" in new and "# ghi chú" in new
    assert "SUB_MAX_WORDS=4" in new and "DEFAULT_SECONDS=32" in new and "TTS_ENGINE=vieneu" in new
    assert "VIXTTS_MODEL_DIR" not in new
    assert "FB_POSTS_PER_DAY=5" in new  # lựa chọn riêng của người dùng: chỉ khuyến nghị qua app.audit, không tự đổi
    assert "SHOT_SECONDS=3.0" in new and changes
    assert mod.upgrade(new)[1] == []  # chạy lần hai không đổi gì thêm


def test_topic_picker_survives_malformed_llm_output():
    assert topics.pick(["chuỗi trần", None, 5, {"topic": "Vì sao mèo luôn rơi bằng bốn chân?", "to_mo": "9", "hop_dinh_dang": 9}], [], 3) \
        == ["Vì sao mèo luôn rơi bằng bốn chân?"]
    assert topics.pick(None, [], 3) == []
