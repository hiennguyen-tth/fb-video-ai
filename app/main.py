"""Chủ đề -> kịch bản -> ảnh -> giọng đọc -> phụ đề -> video Reels 9:16.

Ví dụ:
  python -m app.main "Vì sao bầu trời có màu xanh"
  python -m app.main --file topics.txt
  python -m app.main "Lịch sử cà phê Việt Nam" --review          # dừng để sửa kịch bản
  python -m app.main --resume output/2026-11-14_lich-su-ca-phe   # chạy tiếp thư mục cũ
  python -m app.main --file topics.txt --post                     # làm xong đăng lên mọi fanpage
  python -m app.main "Chủ đề" --post khoahoc,nauan                # chỉ đăng lên các trang này
"""
import argparse
import shutil
import sys
import time
import zlib
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from app import images, llm, subtitles, video  # noqa: E402
from app.tts import build_tts  # noqa: E402
from app.utils import log, read_json, read_wav, require_ffmpeg, slugify, write_json, write_wav  # noqa: E402

LEAD, GAP, TAIL = 0.15, 0.12, 0.35  # khoảng lặng: đầu cảnh, giữa câu, cuối cảnh (giây)


def page_profile(selector):
    """Lĩnh vực / người xem / giọng điệu của trang sẽ đăng (trang đầu tiên trong danh sách)."""
    if not selector:
        return None
    from app import facebook

    pages = facebook.load_pages()
    keys = list(pages) if selector == "all" else [k.strip() for k in selector.split(",")]
    for k in keys:
        p = pages.get(k)
        if p and (p.get("niche") or p.get("audience")):
            return {x: p.get(x, "") for x in ("niche", "audience", "tone")}
    return None


def step_script(workdir, topic, args, profile=None):
    path = workdir / "script.json"
    if path.exists():
        log("Dùng script.json có sẵn")
        return read_json(path)
    script = llm.generate_script(topic, args.scenes, args.seconds, profile)
    write_json(path, script)
    log(f"Kịch bản: \"{script['title']}\" ({len(script['scenes'])} cảnh, viết bởi {script['llm']})")
    if args.review:
        input(f"\n>>> Mở {path} để sửa lời thoại/prompt ảnh, xong nhấn Enter để tiếp tục... ")
        script = read_json(path)
    return script


def step_images(workdir, script, seed_base, skip=()):
    img_dir = workdir / "images"
    img_dir.mkdir(exist_ok=True)
    style = script.get("style", "")
    paths = []
    for i, sc in enumerate(script["scenes"]):
        p = img_dir / f"scene_{i:02d}.jpg"
        if i in skip:  # cảnh này đã có video thật, khỏi tốn lượt tạo ảnh
            paths.append(p)
            continue
        if not p.exists():
            prompt = f"{sc['image_prompt']}, {style}".strip(", ")
            used = images.generate_image(prompt, p, seed=seed_base + i, label=script.get("title", ""),
                                         query=sc.get("video_queries") or sc.get("video_query", ""),
                                         narration=sc["narration"], topic=script.get("topic", ""))
            log(f"  ảnh {i + 1}/{len(script['scenes'])} <- {used}")
        paths.append(p)
    return paths


def step_clips(workdir, script, durations):
    """Theo VISUAL_MODE, tải video thật cho một số cảnh. Cảnh không tìm được clip thì dùng ảnh AI."""
    from app import stock

    n = len(script["scenes"])
    if config.VISUAL_MODE == "image" or not config.PIXABAY_API_KEY:
        if config.VISUAL_MODE != "image" and not config.PIXABAY_API_KEY:
            log("  (chưa có PIXABAY_API_KEY: chỉ dùng ảnh AI)")
        return [None] * n
    clip_dir = workdir / "clips"
    clip_dir.mkdir(exist_ok=True)
    clips, used = [], set()
    for i, sc in enumerate(script["scenes"]):
        p = clip_dir / f"scene_{i:02d}.mp4"
        miss = clip_dir / f"scene_{i:02d}.none"
        if p.exists():
            clips.append(p)
            continue
        if miss.exists() or not stock.scene_uses_video(i, n, sc):
            clips.append(None)
            continue
        try:
            queries = sc.get("video_queries") or [sc.get("video_query", "")]
            cid = stock.fetch_clip(queries, p, durations[i], used,
                                   narration=sc["narration"], topic=script.get("topic", ""))
        except Exception as e:  # noqa: BLE001
            log(f"    video thật cảnh {i + 1} lỗi: {e} -> dùng ảnh AI")
            cid = None
        if cid:
            used.add(cid)
            clips.append(p)
        else:
            miss.touch()  # nhớ là không tìm được, lần --resume khỏi tìm lại
            clips.append(None)
    return clips


def step_audio(workdir, script, tts):
    """Mỗi cảnh: 1 file wav + json mốc thời gian từng câu (để làm phụ đề khớp tiếng)."""
    aud_dir = workdir / "audio"
    aud_dir.mkdir(exist_ok=True)
    results = []
    for i, sc in enumerate(script["scenes"]):
        wav_p, meta_p = aud_dir / f"scene_{i:02d}.wav", aud_dir / f"scene_{i:02d}.json"
        if wav_p.exists() and meta_p.exists():
            data, sr = read_wav(wav_p)
            results.append((data, sr, read_json(meta_p)))
            continue
        t0 = time.time()
        chunks = tts.synth_scene(sc["narration"])
        sr = tts.sample_rate
        parts, meta, cursor = [np.zeros(int(LEAD * sr), np.float32)], [], LEAD
        for text, wav in chunks:
            dur = len(wav) / sr
            meta.append({"text": text, "start": cursor, "end": cursor + dur})
            parts += [wav, np.zeros(int(GAP * sr), np.float32)]
            cursor += dur + GAP
        parts.append(np.zeros(int(TAIL * sr), np.float32))
        data = np.concatenate(parts)
        write_wav(wav_p, data, sr)
        write_json(meta_p, meta)
        log(f"  giọng cảnh {i + 1}/{len(script['scenes'])}: {len(data) / sr:.1f}s (mất {time.time() - t0:.0f}s)")
        results.append((data, sr, meta))
    return results


def scene_frames(n_samples, sr, fps):
    """Số frame hình và số mẫu âm thanh của 1 cảnh, tính bằng số nguyên (không sai số dấu phẩy động).
    frames = ceil(n*fps/sr) nên frames/fps >= n/sr: không cắt mất âm thanh.
    n_pad = round(frames*sr/fps) nên |n_pad/sr - frames/fps| <= 1/(2*sr): lệch tối đa nửa mẫu mỗi cảnh."""
    frames = max(1, -(-n_samples * fps // sr))
    n_pad = max(n_samples, (2 * frames * sr + fps) // (2 * fps))
    return frames, n_pad


def step_timeline(workdir, audio_results, script):
    """Làm tròn độ dài mỗi cảnh theo số frame để hình và tiếng khớp tuyệt đối."""
    fps = config.FPS
    sr = audio_results[0][1]
    narration, events, keywords, frames_list, offset = [], [], [], [], 0.0
    for i, (data, _, meta) in enumerate(audio_results):
        frames, n_pad = scene_frames(len(data), sr, fps)
        exact = frames / fps
        padded = np.zeros(n_pad, np.float32)
        padded[: min(len(data), len(padded))] = data[: len(padded)]
        narration.append(padded)
        for m in meta:
            events += subtitles.split_display(
                m["text"], offset + m["start"], offset + m["end"], config.SUB_MAX_WORDS
            )
        kw = script["scenes"][i].get("keyword", "") if i < len(script["scenes"]) else ""
        if config.KEYWORD_ENABLED and kw and i > 0 and exact > 1.6:  # cảnh 1 đã có tiêu đề ở vị trí này
            keywords.append((offset + 0.12, offset + min(2.4, exact - 0.25), kw))
        frames_list.append(frames)
        offset += exact
    write_wav(workdir / "narration.wav", np.concatenate(narration), sr)
    first_scene = frames_list[0] / fps
    subtitles.build_ass(
        events, workdir / "subs.ass",
        title=script.get("title") if config.SHOW_TITLE else None,
        title_end=min(first_scene, 3.5),
        keywords=keywords,
    )
    return frames_list, offset


def step_video(workdir, image_paths, frames_list, out_name, script=None):
    if config.MOTION_ENGINE == "smooth":
        from app import motion

        clips = [c if c and c.exists() else None for c in (script or {}).get("_clips", [])] or None
        emojis = [sc.get("emoji", "") for sc in script["scenes"]] if script else None
        motion.render(image_paths, frames_list, workdir / "video_noaudio.mp4",
                      seed=zlib.crc32(workdir.name.encode()), clips=clips, emojis=emojis)
        video.final_mux(workdir, "video_noaudio.mp4", "narration.wav", "subs.ass", out_name, video.pick_music())
        return
    sc_dir = workdir / "scenes"
    sc_dir.mkdir(exist_ok=True)
    files = []
    for i, (img, frames) in enumerate(zip(image_paths, frames_list)):
        p = sc_dir / f"scene_{i:02d}_{frames}f.mp4"  # tên chứa số frame: đổi giọng thì render lại
        if not p.exists():
            video.render_scene(img, frames, p, i)
            log(f"  dựng cảnh {i + 1}/{len(image_paths)}")
        files.append(p)
    video.concat(files, sc_dir / "list.txt", workdir / "video_noaudio.mp4")
    video.final_mux(workdir, "video_noaudio.mp4", "narration.wav", "subs.ass", out_name, video.pick_music())


def write_caption(workdir, script):
    text = script.get("caption", "").strip()
    tags = " ".join(llm.clean_hashtags(script.get("hashtags", []), config.MAX_HASHTAGS))
    (workdir / "caption.txt").write_text(f"{text}\n\n{tags}\n", encoding="utf-8")


def write_cover(workdir, video_name):
    """Ảnh bìa = khung hình đầu có sẵn tiêu đề (dùng làm thumbnail khi đăng)."""
    from app.utils import run

    try:
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.4", "-i", str(workdir / video_name),
             "-frames:v", "1", "-q:v", "3", str(workdir / "cover.jpg")])
    except Exception as e:  # noqa: BLE001
        log(f"  (không tạo được ảnh bìa: {str(e)[:80]})")


def make_video(topic, tts, args, workdir=None, page_sel=None):
    t0 = time.time()
    if workdir is None:
        workdir = config.OUTPUT_DIR / f"{datetime.now():%Y-%m-%d_%H%M}_{slugify(topic)}"
    workdir.mkdir(parents=True, exist_ok=True)
    log(f"=== {topic or workdir.name} -> {workdir}")
    if topic:
        from app.topics import format_risk

        risk = format_risk(topic)
        if risk:
            log(f"  LƯU Ý: chủ đề có vẻ {risk}; video chỉ có giọng đọc + hình minh hoạ nên dễ lệch kỳ vọng người xem")

    script = step_script(workdir, topic, args, page_profile(page_sel or args.post))
    est = [max(3.0, len(sc["narration"].split()) / 2.6) for sc in script["scenes"]]  # ước lượng giây/cảnh
    clips = step_clips(workdir, script, est)
    script["_clips"] = clips
    image_paths = step_images(workdir, script, seed_base=zlib.crc32(workdir.name.encode()) % 100000,
                              skip={i for i, c in enumerate(clips) if c})
    audio = step_audio(workdir, script, tts)
    frames_list, total = step_timeline(workdir, audio, script)
    out_name = f"{slugify(script.get('title') or topic)}.mp4"
    step_video(workdir, image_paths, frames_list, out_name, script)
    write_caption(workdir, script)
    write_cover(workdir, out_name)
    if not args.keep_temp:
        from app.clean import slim_folder

        slim_folder(workdir)  # chỉ giữ video cuối + vài file nhỏ; ảnh/âm thanh/clip trung gian xoá ngay
    log(f"XONG: {workdir / out_name} ({total:.0f}s video, mất {(time.time() - t0) / 60:.1f} phút)")
    targets = page_sel or args.post
    if targets:
        from app import facebook

        try:
            facebook.save_targets(workdir, targets)  # để hàng chờ biết đăng lên trang nào nếu chưa tới lượt
            res, err = facebook.post_folder(workdir, targets)
            if any(v.startswith("HÀNG CHỜ") for v in err.values()):
                log("  Video đã vào hàng chờ; tác vụ chạy nền sẽ tự đăng khi tới lượt "
                    "(bật 1 lần: bash scripts/autocomment.sh install)")
            from app.clean import auto_clean

            auto_clean(workdir, list(res) + list(err))
        except Exception as e:  # noqa: BLE001 - video vẫn còn, đăng lại sau bằng app.post
            log(f"Đăng Facebook lỗi: {e}")
            log(f"  Đăng lại sau: python -m app.post {workdir}")
    return workdir / out_name


def main():
    ap = argparse.ArgumentParser(description="Tạo video Facebook Reels từ chủ đề")
    ap.add_argument("topic", nargs="?", help="chủ đề video")
    ap.add_argument("--file", help="file .txt, mỗi dòng một chủ đề (dòng bắt đầu bằng # bị bỏ qua)")
    ap.add_argument("--resume", help="thư mục output cũ để chạy tiếp/dựng lại")
    ap.add_argument("--scenes", type=int, default=config.DEFAULT_SCENES)
    ap.add_argument("--seconds", type=int, default=config.DEFAULT_SECONDS)
    ap.add_argument("--tts", choices=["vieneu", "macsay", "silent"], help="ghi đè TTS_ENGINE")
    ap.add_argument("--review", action="store_true", help="dừng lại cho bạn sửa kịch bản trước khi làm tiếp")
    ap.add_argument("--keep-temp", action="store_true", help="giữ file cảnh trung gian")
    ap.add_argument(
        "--post", nargs="?", const="all", default=None, metavar="TRANG",
        help="làm xong đăng luôn: --post (mọi trang) | --post khoahoc | --post khoahoc,nauan",
    )
    args = ap.parse_args()

    require_ffmpeg()
    jobs = []
    if args.resume:
        jobs.append((None, Path(args.resume), None))
    if args.topic:
        jobs.append((args.topic, None, None))
    if args.file:
        for line in Path(args.file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # "khoahoc,nauan | chủ đề" = chủ đề này chỉ đăng lên các trang đó
            page_sel = None
            if "|" in line:
                page_sel, line = (x.strip() for x in line.split("|", 1))
            jobs.append((line, None, page_sel or None))
    if not jobs:
        ap.error("cần chủ đề, --file hoặc --resume")

    if args.post or any(j[2] for j in jobs):
        from app import facebook

        # báo thiếu token / sai tên trang ngay từ đầu, không đợi làm xong video
        for sel in {args.post} | {j[2] for j in jobs if j[2]}:
            if sel:
                facebook.check_config(sel)
    tts = build_tts(args.tts)  # nạp model 1 lần cho cả loạt video
    ok, failed, skipped = [], [], []
    for idx, (topic, wd, page_sel) in enumerate(jobs):
        from app.clean import disk_free_gb, queued_count

        free = disk_free_gb()
        if free < config.MIN_FREE_GB:
            log(f"DỪNG: ổ đĩa chỉ còn {free:.1f}GB trống (tối thiểu {config.MIN_FREE_GB}GB). "
                f"Còn {len(jobs) - idx} chủ đề chưa làm. Dọn bằng: python -m app.clean")
            break
        if (page_sel or args.post) and queued_count() >= config.MAX_QUEUE:
            log(f"DỪNG: đã có {config.MAX_QUEUE} video chờ đăng (đủ cho nhiều ngày). "
                f"Còn {len(jobs) - idx} chủ đề chưa làm; chạy lại khi hàng chờ vơi bớt (xem: python -m app.post --queue)")
            break
        try:
            ok.append(make_video(topic or "", tts, args, wd, page_sel))
        except KeyboardInterrupt:
            raise
        except llm.WeakScript as e:  # thà bỏ một chủ đề còn hơn đăng một video nhạt
            log(f"BỎ QUA '{topic}': {e}")
            skipped.append(topic)
            if wd is None:
                for d in config.OUTPUT_DIR.glob(f"*_{slugify(topic)}"):
                    if d.is_dir() and not any(d.iterdir()):
                        d.rmdir()
        except Exception as e:  # noqa: BLE001 - 1 video lỗi không làm dừng cả loạt
            log(f"LỖI với '{topic or wd}': {e}")
            failed.append(topic or str(wd))
    log(f"Tổng kết: {len(ok)} thành công, {len(failed)} lỗi, {len(skipped)} chủ đề bị loại vì kịch bản yếu")
    for t in skipped:
        log(f"  - loại: {t} (đổi cách đặt chủ đề cho cụ thể hơn, hoặc: python -m app.topics)")
    for f in failed:
        log(f"  - lỗi: {f} (chạy lại bằng --resume <thư mục> để làm tiếp)")


if __name__ == "__main__":
    main()
