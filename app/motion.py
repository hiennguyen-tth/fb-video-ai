"""Dựng hình cho video: ảnh tĩnh có máy quay trượt/zoom mượt, xen kẽ video thật,
chuyển cảnh mờ dần, emoji minh hoạ nảy lên, thanh tiến độ trên đầu.

Ảnh tĩnh: mỗi frame biến đổi affine dưới-pixel bằng Pillow (không giật như zoompan),
chia cho nhiều nhân CPU. Video thật: FFmpeg giải mã từng frame. Tất cả đổ vào 1 FFmpeg để mã hoá.
"""
import math
import os
import random
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import config
from app.utils import log
from app.video import _vcodec_args

# (tâm x, tâm y) đầu -> cuối, tính theo tỉ lệ 0..1; mức zoom gán trong _move_params
MOVES = {
    "zoom_in": ((0.50, 0.50), (0.50, 0.50)),
    "zoom_out": ((0.50, 0.50), (0.50, 0.50)),
    "pan_left": ((0.62, 0.50), (0.38, 0.50)),
    "pan_right": ((0.38, 0.50), (0.62, 0.50)),
    "pan_up": ((0.50, 0.60), (0.50, 0.40)),
    "pan_down": ((0.50, 0.40), (0.50, 0.60)),
    "zoom_in_left": ((0.50, 0.50), (0.40, 0.45)),
    "zoom_in_right": ((0.50, 0.50), (0.60, 0.45)),
}


def _move_params(name, zmax):
    (x0, y0), (x1, y1) = MOVES[name]
    if name.startswith("zoom_in"):
        z0, z1 = 1.0, zmax
    elif name == "zoom_out":
        z0, z1 = zmax, 1.0
    else:  # pan: phóng sẵn để có chỗ trượt
        z0 = z1 = max(zmax, 1.15)
    return (z0, x0, y0), (z1, x1, y1)


def pick_moves(n, seed):
    rnd = random.Random(seed)
    names = list(MOVES)
    moves, prev = ["zoom_in"], "zoom_in"  # cảnh mở đầu: zoom vào cho cuốn
    for _ in range(n - 1):
        pool = [m for m in names if m.split("_")[0] != prev.split("_")[0]] or names
        prev = rnd.choice(pool)
        moves.append(prev)
    return moves


def plan_shots(span_frames, fps, first_move, seed):
    """Chia 1 cảnh ảnh tĩnh thành các "cú máy" ~SHOT_SECONDS giây: cú đầu toàn cảnh, các cú sau
    cắt thẳng sang cận cảnh (punch-in) ở vị trí khác rồi lại toàn cảnh. Hình đổi liên tục dù chỉ có 1 ảnh.
    Trả về list (tỉ lệ bắt đầu, tỉ lệ kết thúc, move)."""
    sec = span_frames / fps
    target = config.SHOT_SECONDS
    n = 1 if target <= 0 else max(1, min(4, int(round(sec / target))))
    if sec / n < 1.6:  # cú máy quá ngắn gây rối mắt
        n = max(1, int(sec // 1.6))
    rnd = random.Random(seed)
    shots, prev = [], first_move
    for j in range(n):
        if j == 0:
            move = _move_params(first_move, config.ZOOM_MAX)
        elif j % 2 == 1:  # cận cảnh: phóng 1.22-1.3 lần, lệch tâm, trôi nhẹ
            base = rnd.uniform(1.22, 1.3)
            cx, cy = rnd.uniform(0.40, 0.60), rnd.uniform(0.38, 0.55)
            dx, dy = rnd.uniform(-0.04, 0.04), rnd.uniform(-0.03, 0.03)
            move = ((base, cx, cy), (base * 1.06, cx + dx, cy + dy))
        else:  # quay lại toàn cảnh với hướng máy khác
            pool = [m for m in MOVES if m.split("_")[0] != prev.split("_")[0]] or list(MOVES)
            prev = rnd.choice(pool)
            move = _move_params(prev, config.ZOOM_MAX)
        shots.append((j / n, (j + 1) / n, move))
    return shots


def _shot_at(shots, prog):
    for a, b, move in shots:
        if prog < b or b >= 1.0:
            return move, (prog - a) / max(b - a, 1e-6)
    return shots[-1][2], 1.0


def _ease(t):
    t = min(max(t, 0.0), 1.0)
    return 0.5 - 0.5 * math.cos(math.pi * t)  # chậm - nhanh - chậm như máy quay thật


def crop_rect(sw, sh, move, progress):
    """Vùng ảnh gốc (left, top, vw, vh) được phóng lên toàn khung tại thời điểm progress.
    z >= 1 nên vw <= sw; tâm bị kẹp trong [vw/2, sw - vw/2] nên 0 <= left và left + vw <= sw
    (tương tự theo chiều dọc): khung hình không bao giờ lộ viền đen."""
    (z0, x0, y0), (z1, x1, y1) = move
    e = _ease(progress)
    z = max(1.0, z0 + (z1 - z0) * e)
    vw, vh = sw / z, sh / z
    cx = min(max((x0 + (x1 - x0) * e) * sw, vw / 2), sw - vw / 2)
    cy = min(max((y0 + (y1 - y0) * e) * sh, vh / 2), sh - vh / 2)
    return cx - vw / 2, cy - vh / 2, vw, vh


def _frame(src, move, progress):
    W, H = config.WIDTH, config.HEIGHT
    left, top, vw, vh = crop_rect(src.width, src.height, move, progress)
    return src.transform((W, H), Image.AFFINE, (vw / W, 0, left, 0, vh / H, top), resample=Image.BICUBIC)


# ---------------- Tiến trình con cho ảnh tĩnh ----------------
_W = {}


def _init_worker(image_paths, moves, width, height):
    config.WIDTH, config.HEIGHT = width, height
    _W["src"] = {
        i: Image.open(p).convert("RGB").resize((width, height), Image.LANCZOS)
        for i, p in image_paths.items()
    }
    _W["moves"] = moves


def _render_still(job):
    k, prog = job
    move, local = _shot_at(_W["moves"][k], prog)
    return _frame(_W["src"][k], move, local).tobytes()


# ---------------- Video thật ----------------
def _count_frames(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
         "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    ).stdout.strip()
    try:
        return int(out.split(",")[0])
    except ValueError:
        return 0


def _clip_frames(path, n):
    """Phát đúng n frame từ clip (đọc dần, không giữ trong RAM).
    Clip ngắn hơn cảnh: làm chậm tối đa 1.6 lần cho tự nhiên, ngắn quá nữa thì lặp lại."""
    W, H, fps = config.WIDTH, config.HEIGHT, config.FPS
    size = W * H * 3
    have = _count_frames(path) or n
    ratio = n / have
    vf, pre = f"fps={fps}", []
    if ratio > 1:
        slow = min(ratio, 1.6)
        vf = f"setpts={slow:.4f}*PTS,fps={fps}"
        if ratio > 1.6:
            pre = ["-stream_loop", "-1"]
    cmd = ["ffmpeg", "-loglevel", "error", *pre, "-i", str(path), "-vf", vf,
           "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    got, last = 0, None
    try:
        while got < n:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            last = buf
            got += 1
            yield buf
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()
    if last is None:
        raise RuntimeError(f"Không đọc được clip {path}")
    for _ in range(n - got):  # phòng thiếu vài frame cuối
        yield last


# ---------------- Emoji & thanh tiến độ ----------------
_EMOJI_FONTS = [
    ("/System/Library/Fonts/Apple Color Emoji.ttc", 160),
    ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", 109),
]


@lru_cache(maxsize=64)
def emoji_image(ch, px):
    for path, fsize in _EMOJI_FONTS:
        if not Path(path).exists():
            continue
        try:
            font = ImageFont.truetype(path, fsize)
            canvas = Image.new("RGBA", (fsize * 3, fsize * 3), (0, 0, 0, 0))
            ImageDraw.Draw(canvas).text(
                (fsize * 1.5, fsize * 1.5), ch, font=font, embedded_color=True, anchor="mm"
            )
            bbox = canvas.getbbox()
            if not bbox:
                continue
            img = canvas.crop(bbox)
            scale = px / max(img.size)
            return img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
        except Exception:  # noqa: BLE001
            continue
    return None


def _overlay_emoji(frame, emo, t, dur, side):
    """Emoji nảy lên (pop) đầu cảnh, lơ lửng nhẹ, mờ đi cuối cảnh."""
    if emo is None or dur < 1.2:
        return
    start, end = 0.25, dur - 0.2
    if t < start or t > end:
        return
    a = t - start
    if a < 0.35:  # pop: 0 -> 1.15 -> 1
        x = a / 0.35
        scale = 1.15 * math.sin(x * math.pi / 2) if x < 0.7 else 1.15 - 0.15 * (x - 0.7) / 0.3
    else:
        scale = 1.0
    alpha = min(1.0, (end - t) / 0.25)
    bob = math.sin(a * 2.2) * 12
    rot = math.sin(a * 1.6) * 6
    img = emo
    if scale != 1.0:
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.BILINEAR)
    img = img.rotate(rot, resample=Image.BICUBIC, expand=True)
    if alpha < 1:
        img.putalpha(img.getchannel("A").point(lambda v: int(v * alpha)))
    W, H = config.WIDTH, config.HEIGHT
    cx = int(W * (0.78 if side else 0.22))
    cy = int(H * 0.36 + bob)  # dưới vùng tiêu đề/nhãn từ khoá, trên phụ đề
    frame.paste(img, (cx - img.width // 2, cy - img.height // 2), img)


def _overlay_progress(frame, f, total):
    W = config.WIDTH
    y = int(config.HEIGHT * 0.012)  # dưới tai thỏ/thanh trạng thái một chút
    d = ImageDraw.Draw(frame)
    d.rectangle((0, y, W, y + 7), fill=(255, 255, 255, 60))
    d.rectangle((0, y, int(W * (f + 1) / total), y + 7), fill=(255, 214, 0))


# ---------------- Ghép tất cả ----------------
def render(image_paths, frames_list, out_path, seed=0, clips=None, emojis=None):
    """image_paths[i]: ảnh của cảnh i; clips[i]: đường dẫn video thật (hoặc None); emojis[i]: ký tự emoji."""
    import multiprocessing as mp

    W, H, fps = config.WIDTH, config.HEIGHT, config.FPS
    n = len(frames_list)
    clips = clips or [None] * n
    emojis = emojis or [""] * n
    trans = max(0, int(round(config.TRANSITION_SEC * fps)))
    spans = [f + (trans if i < n - 1 else 0) for i, f in enumerate(frames_list)]
    moves = [plan_shots(spans[i], fps, m, seed + 31 * i) for i, m in enumerate(pick_moves(n, seed))]
    total = sum(frames_list)
    emo_px = int(W * 0.24)
    emo_imgs = [emoji_image(e, emo_px) if (config.EMOJI_ENABLED and e) else None for e in emojis]
    if config.EMOJI_ENABLED and any(emojis) and not any(emo_imgs):
        log("  (không tìm thấy font emoji trên máy, bỏ qua emoji)")
    rnd = random.Random(seed + 7)
    sides = [rnd.random() < 0.5 for _ in range(n)]

    still_idx = {i: str(p) for i, p in enumerate(image_paths) if not clips[i]}
    workers = max(1, min(config.MOTION_WORKERS or (os.cpu_count() or 2) - 1, 6))
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
        "-vf", "format=yuv420p", *_vcodec_args("14M"), "-r", str(fps), str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    pool = None
    if still_idx:
        pool = mp.get_context("spawn").Pool(
            workers, initializer=_init_worker, initargs=(still_idx, moves, W, H)
        )
    out_f, tail, next_report = 0, [], 0
    try:
        for k in range(n):
            if clips[k]:
                src = _clip_frames(clips[k], spans[k])
            else:
                jobs = [(k, i / max(spans[k] - 1, 1)) for i in range(spans[k])]
                src = pool.imap(_render_still, jobs, chunksize=4)
            new_tail = []
            for local, raw in enumerate(src):
                if local >= frames_list[k]:  # phần dư để mờ sang cảnh sau
                    new_tail.append(raw)
                    continue
                frame = Image.frombytes("RGB", (W, H), raw)
                if k > 0 and local < len(tail):
                    prev = Image.frombytes("RGB", (W, H), tail[local])
                    frame = Image.blend(prev, frame, _ease((local + 1) / (len(tail) + 1)))
                _overlay_emoji(frame, emo_imgs[k], local / fps, frames_list[k] / fps, sides[k])
                if config.PROGRESS_BAR:
                    _overlay_progress(frame, out_f, total)
                proc.stdin.write(frame.tobytes())
                out_f += 1
                if out_f >= next_report:
                    log(f"  dựng hình {100 * out_f // total}% ({workers} luồng)")
                    next_report += max(total // 5, 1)
            tail = new_tail
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="ignore")
        if proc.wait() != 0:
            raise RuntimeError(f"FFmpeg lỗi khi mã hoá: {err[-800:]}")
    except BrokenPipeError:
        err = proc.stderr.read().decode(errors="ignore")
        raise RuntimeError(f"FFmpeg dừng giữa chừng: {err[-800:]}") from None
    finally:
        if pool:
            pool.terminate()
    log("  dựng hình 100%")
