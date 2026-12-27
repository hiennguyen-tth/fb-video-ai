"""Cấu hình chung, đọc từ file .env (xem .env.example)."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # chạy được cả khi chưa cài python-dotenv
    load_dotenv = None

ROOT = Path(__file__).resolve().parent
if load_dotenv:
    load_dotenv(ROOT / ".env")


def env(key, default=None):
    v = os.getenv(key)
    return v if v not in (None, "") else default


def env_int(key, default):
    return int(env(key, default))


def env_float(key, default):
    return float(env(key, default))


def env_list(key, default):
    return [x.strip() for x in env(key, default).split(",") if x.strip()]


def env_path(key, default):
    p = Path(env(key, str(default))).expanduser()
    return p if p.is_absolute() else ROOT / p


def env_bool(key, default):
    return str(env(key, default)).lower() in ("1", "true", "yes", "on")


# ---------- LLM (viết kịch bản) ----------
LLM_PROVIDERS = env_list("LLM_PROVIDERS", "gemini,groq,ollama")  # thử lần lượt
GEMINI_API_KEY = env("GEMINI_API_KEY")
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-flash-latest")
GROQ_API_KEY = env("GROQ_API_KEY")
GROQ_MODEL = env("GROQ_MODEL", "openai/gpt-oss-120b")
OLLAMA_URL = env("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = env("OLLAMA_MODEL", "qwen2.5:7b")
LLM_TIMEOUT = env_int("LLM_TIMEOUT", 180)

# ---------- Ảnh ----------
IMAGE_PROVIDERS = env_list("IMAGE_PROVIDERS", "cloudflare,pollinations,pixabay,placeholder")
CF_ACCOUNT_ID = env("CF_ACCOUNT_ID")
CF_API_TOKEN = env("CF_API_TOKEN")
CF_IMAGE_MODEL = env("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
CF_STEPS = env_int("CF_STEPS", 4)
POLLINATIONS_API_KEY = env("POLLINATIONS_API_KEY")
POLLINATIONS_MODEL = env("POLLINATIONS_MODEL", "flux")
IMAGE_STYLE = env(
    "IMAGE_STYLE",
    "cinematic lighting, highly detailed, vibrant colors, vertical composition, no text, no watermark",
)

# ---------- Giọng đọc ----------
TTS_ENGINE = env("TTS_ENGINE", "vieneu")  # vieneu | macsay | silent
TTS_MODEL = env("TTS_MODEL", "v3turbo")  # v3turbo (hay, 48kHz) | v3nano (nhẹ, cho máy yếu)
TTS_PRECISION = env("TTS_PRECISION", "fp32")  # fp32 (chuẩn) | int8 (nhanh hơn, có thể méo tiếng trên một số CPU)
TTS_THREADS = env_int("TTS_THREADS", 0)  # 0 = tự chọn
VOICE = env("VOICE", "")  # tên giọng có sẵn, ví dụ "Hải Đăng", "Mai Anh"; trống = giọng mặc định
VOICE_REF = env("VOICE_REF")  # file wav 3-8 giây để nhân bản giọng (ưu tiên hơn VOICE)
MACSAY_VOICE = env("MACSAY_VOICE", "Linh")
VOICE_TEMPERATURE = env_float("VOICE_TEMPERATURE", 0.8)  # thấp = đều, ổn định | cao = biểu cảm hơn
VOICE_SPEED = env_float("VOICE_SPEED", 1.05)  # 1.0 bình thường, 1.05-1.15 nhanh hơn kiểu Reels
NORMALIZER = env("NORMALIZER", "builtin")  # builtin | vinorm (vinorm thường không chạy trên macOS)

# ---------- Video ----------
WIDTH = env_int("WIDTH", 1080)
HEIGHT = env_int("HEIGHT", 1920)
FPS = env_int("FPS", 30)
VIDEO_ENCODER = env("VIDEO_ENCODER", "auto")  # auto | h264_videotoolbox | libx264
ZOOM_MAX = env_float("ZOOM_MAX", 1.15)
MOTION_ENGINE = env("MOTION_ENGINE", "smooth")  # smooth (mượt, có chuyển cảnh) | ffmpeg (kiểu cũ, nhanh hơn)
TRANSITION_SEC = env_float("TRANSITION_SEC", 0.25)  # thời gian mờ dần giữa 2 cảnh, 0 = cắt thẳng
MOTION_WORKERS = env_int("MOTION_WORKERS", 0)  # 0 = tự chọn theo số nhân CPU
SUB_ANIM = env_bool("SUB_ANIM", True)  # phụ đề bật nảy nhẹ khi xuất hiện
SUB_KARAOKE = env_bool("SUB_KARAOKE", True)  # chữ đổi màu theo từng từ đang đọc
EMOJI_ENABLED = env_bool("EMOJI_ENABLED", True)  # emoji minh hoạ nảy lên trong từng cảnh
PROGRESS_BAR = env_bool("PROGRESS_BAR", True)  # thanh tiến độ mỏng trên đầu video
# Hình ảnh: auto = AI biên kịch chọn từng cảnh | image = toàn ảnh AI | mixed = xen kẽ | video = ưu tiên video thật
VISUAL_MODE = env("VISUAL_MODE", "auto")
# Dùng Gemini "nhìn" video/ảnh lấy từ kho Pixabay, loại hình lạc đề (cần GEMINI_API_KEY)
VISUAL_CHECK = env_bool("VISUAL_CHECK", True)
VISUAL_MIN_SCORE = env_float("VISUAL_MIN_SCORE", 6)
VISION_MODEL = env("VISION_MODEL", "gemini-flash-lite-latest")
# Gemini hết lượt free thì chấm bằng model nhìn ảnh chạy trên máy qua Ollama (ollama pull qwen2.5vl:3b)
VISION_PROVIDERS = env_list("VISION_PROVIDERS", "gemini,ollama")
OLLAMA_VISION_MODEL = env("OLLAMA_VISION_MODEL", "qwen2.5vl:3b")
PIXABAY_API_KEY = env("PIXABAY_API_KEY")
MUSIC_ENABLED = env_bool("MUSIC_ENABLED", True)
MUSIC_VOLUME = env_float("MUSIC_VOLUME", 0.12)
MUSIC_DIR = ROOT / "assets" / "music"
FONTS_DIR = ROOT / "assets" / "fonts"
SUB_FONT = env("SUB_FONT", "Arial")
SUB_FONT_SIZE = env_int("SUB_FONT_SIZE", 84)
SUB_MAX_WORDS = env_int("SUB_MAX_WORDS", 4)  # 3-4 từ mỗi lần hiện: đọc kịp trên điện thoại
# Vùng an toàn của Reels: 35% dưới (caption, nút bấm) và ~14% trên bị giao diện che
SUB_MARGIN_BOTTOM = env_float("SUB_MARGIN_BOTTOM", 0.37)
TITLE_MARGIN_TOP = env_float("TITLE_MARGIN_TOP", 0.15)
KEYWORD_ENABLED = env_bool("KEYWORD_ENABLED", True)  # nhãn từ khoá in to đầu mỗi cảnh
SHOT_SECONDS = env_float("SHOT_SECONDS", 3.0)  # ảnh tĩnh: đổi góc máy mỗi ~3 giây (0 = tắt)
SHOW_TITLE = env_bool("SHOW_TITLE", True)

# ---------- Kịch bản ----------
DEFAULT_SCENES = env_int("DEFAULT_SCENES", 6)
DEFAULT_SECONDS = env_int("DEFAULT_SECONDS", 32)  # 25-40 giây: đủ kể trọn một ý, dễ được xem hết
MIN_WORDS_SENTENCE = env_int("MIN_WORDS_SENTENCE", 6)  # câu ngắn hơn mức này sẽ được gộp khi đọc
# Cổng chất lượng: AI chấm kịch bản (hook, cụ thể, mạch, kết, trung thực), chưa đạt thì viết lại
SCRIPT_REVIEW = env_bool("SCRIPT_REVIEW", True)
SCRIPT_MIN_SCORE = env_float("SCRIPT_MIN_SCORE", 7)  # dưới mức này: viết lại theo lỗi được nêu
SCRIPT_REJECT_SCORE = env_float("SCRIPT_REJECT_SCORE", 5.5)  # viết lại rồi vẫn dưới mức này: bỏ chủ đề
SCRIPT_MAX_REWRITES = env_int("SCRIPT_MAX_REWRITES", 1)
OUTPUT_DIR = env_path("OUTPUT_DIR", "output")

# ---------- Đăng Facebook Fanpage ----------
FB_PAGE_ID = env("FB_PAGE_ID")
FB_PAGE_TOKEN = env("FB_PAGE_TOKEN")
FB_APP_ID = env("FB_APP_ID")
FB_APP_SECRET = env("FB_APP_SECRET")
FB_GRAPH_VERSION = env("FB_GRAPH_VERSION", "v26.0")
FB_POST_MODE = env("FB_POST_MODE", "published")  # published | draft | scheduled
FB_SCHEDULE_INTERVAL_MIN = env_int("FB_SCHEDULE_INTERVAL_MIN", 90)  # giãn cách giữa các bài hẹn giờ
FB_DAILY_LIMIT = env_int("FB_DAILY_LIMIT", 25)  # Meta giới hạn 30 reels/24h qua API
FB_FIRST_COMMENT = env("FB_FIRST_COMMENT", "")
# Rải bài: mỗi trang tối đa FB_POSTS_PER_DAY bài/ngày, chia đều trong khung giờ FB_POST_HOURS.
# Dư thì hẹn sang ngày sau (scheduled) hoặc để hàng chờ, chạy nền tự đăng tiếp (published).
FB_POSTS_PER_DAY = env_int("FB_POSTS_PER_DAY", 3)  # ít mà chất: đăng dày nội dung giống nhau dễ bị giảm phân phối
FB_POST_HOURS = env("FB_POST_HOURS", "7-22")
# Giờ đăng cố định, ví dụ "11:45,19:30,21:15" (ưu tiên hơn FB_POSTS_PER_DAY/FB_POST_HOURS); trống = chia đều
FB_POST_TIMES = env("FB_POST_TIMES", "")
FB_AI_LABEL = env_bool("FB_AI_LABEL", True)  # khai báo video tạo bằng AI với Facebook (is_ai_generated)
FB_SEND_TITLE = env_bool("FB_SEND_TITLE", True)  # gửi tiêu đề Reel (seo_title)
FB_UPLOAD_COVER = env_bool("FB_UPLOAD_COVER", True)  # thử đặt ảnh bìa có tiêu đề (bỏ qua nếu Facebook từ chối)
MAX_HASHTAGS = env_int("MAX_HASHTAGS", 5)
FB_SPREAD_PUBLISHED = env_bool("FB_SPREAD_PUBLISHED", True)  # bình luận đầu tiên (link) khi chỉ dùng 1 trang qua .env
# Nhiều fanpage: khai báo trong pages.json (tạo tự động bằng scripts/fb_token.py).
# Không có pages.json thì dùng 1 trang từ FB_PAGE_ID/FB_PAGE_TOKEN ở trên.
PAGES_FILE = env_path("PAGES_FILE", "pages.json")
# Sau khi đăng thành công lên ĐỦ các trang:
#   folder = xoá cả thư mục video (lịch sử đăng vẫn giữ trong output/fb_history.json)
#   media  = chỉ xoá video/ảnh/âm thanh, giữ script.json, caption.txt
#   off    = không xoá gì
_ac = str(env("AUTO_CLEAN", "folder")).lower()
MIN_FREE_GB = env_float("MIN_FREE_GB", 5)  # ổ đĩa còn ít hơn mức này thì dừng làm video mới
MAX_QUEUE = env_int("MAX_QUEUE", 40)  # đã có từng này video chờ đăng thì dừng làm thêm
AUTO_CLEAN = {"true": "folder", "1": "folder", "yes": "folder", "false": "off", "0": "off", "no": "off"}.get(_ac, _ac)
