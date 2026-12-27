"""Các engine giọng đọc. Mỗi engine trả về danh sách (câu, mảng âm thanh float32) + sample rate.

- vieneu : VieNeu-TTS v3 chạy local (CPU/ONNX, không cần GPU), giọng tự nhiên, có sẵn nhiều giọng.
- macsay : lệnh `say` có sẵn của macOS (giọng Linh). Nhanh, dùng để test pipeline.
- silent : im lặng theo độ dài chữ, chỉ để test dựng video.
"""
import subprocess
import tempfile
from pathlib import Path

import numpy as np

import config
from app.textnorm import normalize, split_chunks
from app.utils import log, read_wav


def _trim_silence(wav, sr, thresh=0.012, pad=0.04):
    """Cắt khoảng lặng thừa đầu/cuối mỗi câu để nhịp đọc liền mạch, tự nhiên hơn."""
    if len(wav) == 0:
        return wav
    win = max(1, int(sr * 0.02))
    energy = np.sqrt(np.convolve(wav ** 2, np.ones(win) / win, mode="same"))
    idx = np.where(energy > thresh)[0]
    if len(idx) == 0:
        return wav
    a = max(0, idx[0] - int(pad * sr))
    b = min(len(wav), idx[-1] + int(pad * 2 * sr))
    return wav[a:b]


def _change_speed(wav, speed):
    """Đổi tốc độ không đổi cao độ, dùng librosa (cài sẵn theo VieNeu-TTS)."""
    try:
        import librosa

        return librosa.effects.time_stretch(np.asarray(wav, dtype=np.float32), rate=speed)
    except Exception:  # noqa: BLE001
        return wav


class BaseTTS:
    sample_rate = 24000

    def synth(self, text):
        raise NotImplementedError

    def synth_scene(self, narration):
        text = normalize(narration)
        out = []
        for chunk in split_chunks(text):
            out.append((chunk, self.synth(chunk)))
        return out


class SilentTTS(BaseTTS):
    def synth(self, text):
        return np.zeros(int(self.sample_rate * max(1.0, len(text) / 14)), dtype=np.float32)


class MacSayTTS(BaseTTS):
    def synth(self, text):
        with tempfile.TemporaryDirectory() as d:
            aiff, wav = Path(d) / "a.aiff", Path(d) / "a.wav"
            subprocess.run(["say", "-v", config.MACSAY_VOICE, "-o", str(aiff), text], check=True)
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff),
                 "-ac", "1", "-ar", str(self.sample_rate), "-sample_fmt", "s16", str(wav)],
                check=True,
            )
            data, _ = read_wav(wav)
            return data


class VieNeuTTS(BaseTTS):
    """VieNeu-TTS v3 (Apache 2.0, dùng thương mại được). Trên Mac chạy CPU bằng ONNX, không cần torch.
    Model tự tải về lần đầu (~vài trăm MB, lưu trong cache Hugging Face)."""

    def __init__(self):
        try:
            from vieneu import Vieneu
        except ImportError:
            raise SystemExit("Chưa cài VieNeu-TTS: pip install -r requirements-tts.txt") from None
        log(f"Nạp VieNeu-TTS ({config.TTS_MODEL}, lần đầu sẽ tải model, mất vài phút)...")
        kwargs = {"mode": config.TTS_MODEL}
        if config.TTS_MODEL == "v3turbo":
            kwargs["precision"] = config.TTS_PRECISION
            if config.TTS_THREADS:
                kwargs["threads"] = config.TTS_THREADS
        self.engine = Vieneu(**kwargs)
        self.sample_rate = int(getattr(self.engine, "sample_rate", 48000))
        self.voice, self.ref = self._pick_voice()
        log(f"Giọng đọc: {self.ref or self.voice or 'mặc định của model'}")

    def presets(self):
        try:
            return self.engine.list_preset_voices()  # [(nhãn hiển thị, tên giọng)]
        except Exception:  # noqa: BLE001
            return []

    def _pick_voice(self):
        if config.VOICE_REF:  # nhân bản giọng từ file mẫu 3-8 giây
            p = Path(config.VOICE_REF).expanduser()
            if not p.is_absolute():
                p = config.ROOT / p
            if not p.exists():
                raise SystemExit(f"Không thấy VOICE_REF: {p}")
            return None, str(p)
        if config.VOICE:
            names = [n for _, n in self.presets()]
            if names and config.VOICE not in names:
                raise SystemExit(
                    f"Không có giọng '{config.VOICE}'. Các giọng có sẵn: {', '.join(names)}\n"
                    "Nghe thử: python scripts/voice_test.py"
                )
            return config.VOICE, None
        return None, None

    def use_voice(self, voice=None, ref=None):
        self.voice, self.ref = voice, ref

    def synth(self, text):
        wav = self.engine.infer(
            text,
            voice=self.voice,
            ref_audio=self.ref,
            temperature=config.VOICE_TEMPERATURE,
        )
        wav = np.asarray(wav, dtype=np.float32).reshape(-1)
        if config.VOICE_SPEED != 1.0:
            wav = _change_speed(wav, config.VOICE_SPEED)
        return _trim_silence(wav, self.sample_rate)


def build_tts(engine=None):
    engine = engine or config.TTS_ENGINE
    if engine == "vieneu":
        return VieNeuTTS()
    if engine == "macsay":
        return MacSayTTS()
    if engine == "silent":
        return SilentTTS()
    raise SystemExit(f"TTS_ENGINE không hợp lệ: {engine}")
