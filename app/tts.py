"""Các engine giọng đọc. Mỗi engine trả về danh sách (câu, mảng âm thanh float32) + sample rate.

- vixtts : viXTTS (capleaf/viXTTS) chạy local, giọng tự nhiên nhất. Mặc định chạy CPU.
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
    """Đổi tốc độ không đổi cao độ, dùng librosa (đã có sẵn theo thư viện TTS)."""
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


class VixTTS(BaseTTS):
    REQUIRED = ["model.pth", "config.json", "vocab.json"]

    def __init__(self):
        import torch
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts

        self.torch = torch
        model_dir = config.VIXTTS_MODEL_DIR
        missing = [f for f in self.REQUIRED if not (model_dir / f).exists()]
        if missing:
            raise SystemExit(
                f"Thiếu file model viXTTS {missing} trong {model_dir}.\n"
                "Chạy: python scripts/download_models.py"
            )
        ref = self._find_reference(model_dir)
        log(f"Nạp viXTTS trên {config.TTS_DEVICE} (lần đầu mất ~30-60s)...")
        cfg = XttsConfig()
        cfg.load_json(str(model_dir / "config.json"))
        self.model = Xtts.init_from_config(cfg)
        self.model.load_checkpoint(cfg, checkpoint_dir=str(model_dir), use_deepspeed=False)
        self.model.to(config.TTS_DEVICE)
        self.model.eval()
        self.sample_rate = cfg.audio.output_sample_rate
        log(f"Giọng mẫu: {ref}")
        with torch.inference_mode():
            self.gpt_cond_latent, self.speaker_embedding = self.model.get_conditioning_latents(
                audio_path=str(ref),
                gpt_cond_len=self.model.config.gpt_cond_len,
                max_ref_length=self.model.config.max_ref_len,
                sound_norm_refs=self.model.config.sound_norm_refs,
            )

    @staticmethod
    def _find_reference(model_dir):
        if config.VOICE_REF:
            p = Path(config.VOICE_REF).expanduser()
            if not p.is_absolute():
                p = config.ROOT / p
            if not p.exists():
                raise SystemExit(f"Không thấy VOICE_REF: {p}")
            return p
        for cand in ["vi_sample.wav", "samples/nam-calm.wav"]:
            if (model_dir / cand).exists():
                return model_dir / cand
        wavs = sorted((config.ROOT / "assets" / "voices").glob("*.wav"))
        if wavs:
            return wavs[0]
        raise SystemExit("Chưa có giọng mẫu. Đặt file .wav 6-15 giây vào assets/voices/ hoặc set VOICE_REF")

    @staticmethod
    def _keep_len(text):
        # viXTTS hay sinh tiếng thừa ở cuối câu ngắn -> cắt bớt (theo demo chính thức)
        words = len(text.split())
        punct = sum(text.count(c) for c in ".!?,")
        if words < 5:
            return 15000 * words + 2000 * punct
        if words < 10:
            return 13000 * words + 2000 * punct
        return -1

    def synth(self, text):
        kwargs = dict(
            text=text,
            language="vi",
            gpt_cond_latent=self.gpt_cond_latent,
            speaker_embedding=self.speaker_embedding,
            # temperature cao hơn mặc định (0.3) cho giọng có ngữ điệu, bớt đều đều
            temperature=config.VOICE_TEMPERATURE,
            length_penalty=1.0,
            repetition_penalty=10.0,
            top_k=50,
            top_p=0.85,
            enable_text_splitting=True,
        )
        with self.torch.inference_mode():
            try:
                out = self.model.inference(speed=config.VOICE_SPEED, **kwargs)
            except TypeError:  # bản TTS cũ chưa có tham số speed
                out = self.model.inference(**kwargs)
                if config.VOICE_SPEED != 1.0:
                    out["wav"] = _change_speed(out["wav"], config.VOICE_SPEED)
        wav = np.asarray(out["wav"], dtype=np.float32)
        keep = self._keep_len(text)
        wav = wav[:keep] if keep > 0 else wav
        return _trim_silence(wav, self.sample_rate)


def build_tts(engine=None):
    engine = engine or config.TTS_ENGINE
    if engine == "vixtts":
        return VixTTS()
    if engine == "macsay":
        return MacSayTTS()
    if engine == "silent":
        return SilentTTS()
    raise SystemExit(f"TTS_ENGINE không hợp lệ: {engine}")
