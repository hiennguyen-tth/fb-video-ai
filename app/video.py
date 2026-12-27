"""Dựng video bằng FFmpeg: ảnh -> cảnh có hiệu ứng zoom -> nối -> phụ đề + giọng + nhạc."""
import random
import subprocess
from functools import lru_cache

import config
from app.utils import log, run


@lru_cache(maxsize=1)
def encoder():
    if config.VIDEO_ENCODER != "auto":
        return config.VIDEO_ENCODER
    out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    return "h264_videotoolbox" if "h264_videotoolbox" in out else "libx264"


def _vcodec_args(bitrate):
    if encoder() == "h264_videotoolbox":  # encoder phần cứng của Mac: nhanh, mát máy
        return ["-c:v", "h264_videotoolbox", "-b:v", bitrate, "-profile:v", "high", "-allow_sw", "1"]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-profile:v", "high"]


def render_scene(image, frames, out_path, index):
    """Ken Burns: cảnh chẵn zoom vào, cảnh lẻ zoom ra, tâm ảnh cố định."""
    W, H, fps, zmax = config.WIDTH, config.HEIGHT, config.FPS, config.ZOOM_MAX
    inc = (zmax - 1.0) / max(frames, 1)
    if index % 2 == 0:
        z = f"min(1+{inc:.6f}*on,{zmax})"
    else:
        z = f"max({zmax}-{inc:.6f}*on,1)"
    # phóng ảnh lên 1.5x trước khi zoompan để chuyển động mượt, đỡ rung
    vf = (
        f"scale={int(W * 1.5)}:{int(H * 1.5)},"
        f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={W}x{H}:fps={fps},format=yuv420p"
    )
    run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(image), "-vf", vf,
        "-frames:v", str(frames), "-r", str(fps), *_vcodec_args("14M"), "-an", str(out_path),
    ])


def concat(scene_files, list_path, out_path):
    def q(p):
        return str(p.resolve()).replace("'", "'\\''")

    list_path.write_text("".join(f"file '{q(p)}'\n" for p in scene_files), encoding="utf-8")
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(list_path), "-c", "copy", str(out_path)])


def pick_music():
    if not config.MUSIC_ENABLED or not config.MUSIC_DIR.exists():
        return None
    files = [p for p in config.MUSIC_DIR.iterdir() if p.suffix.lower() in (".mp3", ".m4a", ".wav", ".aac")]
    return random.choice(files) if files else None


def final_mux(workdir, video_name, narration_name, subs_name, out_name, music=None):
    """Đốt phụ đề, trộn nhạc nền nhỏ dưới giọng đọc, chuẩn hoá âm lượng ~ -14 LUFS."""
    sub_filter = f"subtitles={subs_name}"
    if config.FONTS_DIR.exists() and any(config.FONTS_DIR.iterdir()):
        fontsdir = str(config.FONTS_DIR).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        sub_filter += f":fontsdir='{fontsdir}'"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", video_name, "-i", narration_name]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music)]
        audio = (
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo[voice];"
            f"[2:a]aresample=48000,aformat=channel_layouts=stereo,volume={config.MUSIC_VOLUME}[bgm];"
            f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11[a]"
        )
    else:
        audio = "[1:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-14:TP=-1.5:LRA=11[a]"
    cmd += [
        "-filter_complex", f"[0:v]{sub_filter},format=yuv420p[v];{audio}",
        "-map", "[v]", "-map", "[a]", *_vcodec_args("8M"), "-r", str(config.FPS),
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest",
        "-movflags", "+faststart", out_name,
    ]
    log(f"Xuất video cuối (encoder: {encoder()}{', có nhạc nền' if music else ''})...")
    run(cmd, cwd=workdir)
