"""Lấy Page token KHÔNG hết hạn cho TẤT CẢ fanpage bạn quản lý và ghi vào pages.json.

Cách dùng:
  1. Điền FB_APP_ID, FB_APP_SECRET vào .env
  2. Graph API Explorer: chọn app, thêm quyền pages_show_list, pages_read_engagement,
     pages_manage_posts, read_insights (để xem số liệu bằng python -m app.stats)
     -> Generate Access Token (tick chọn mọi fanpage muốn đăng) -> copy token
  3. python scripts/fb_token.py <token_vừa_copy>
  4. Mở pages.json: đổi tên key cho dễ nhớ, tắt trang không dùng ("enabled": false), chỉnh mode

Chạy lại bất cứ lúc nào (thêm trang mới, token bị thu hồi): cài đặt riêng từng trang được giữ nguyên.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

if len(sys.argv) < 2:
    raise SystemExit(__doc__)
if not (config.FB_APP_ID and config.FB_APP_SECRET):
    raise SystemExit("Thiếu FB_APP_ID / FB_APP_SECRET trong .env")

G = f"https://graph.facebook.com/{config.FB_GRAPH_VERSION}"


def slug(name):
    name = name.replace("đ", "d").replace("Đ", "D")
    name = "".join(c for c in unicodedata.normalize("NFD", name) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "", name.lower())[:20] or "page"


r = requests.get(f"{G}/oauth/access_token", params={
    "grant_type": "fb_exchange_token",
    "client_id": config.FB_APP_ID,
    "client_secret": config.FB_APP_SECRET,
    "fb_exchange_token": sys.argv[1],
}, timeout=30).json()
if "access_token" not in r:
    raise SystemExit(f"Đổi token lỗi: {r}")

pages, url = [], f"{G}/me/accounts"
params = {"access_token": r["access_token"], "fields": "id,name,access_token,tasks", "limit": 100}
while url:  # phân trang nếu quản lý nhiều fanpage
    resp = requests.get(url, params=params, timeout=30).json()
    if "data" not in resp:
        raise SystemExit(f"Không lấy được danh sách trang: {resp}")
    pages += resp["data"]
    url, params = resp.get("paging", {}).get("next"), None
if not pages:
    raise SystemExit("Không thấy fanpage nào. Khi Generate token nhớ tick chọn các fanpage.")

path = config.PAGES_FILE
existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
by_id = {str(v.get("id")): k for k, v in existing.items() if isinstance(v, dict)}

for p in pages:
    can_post = "CREATE_CONTENT" in p.get("tasks", [])
    key = by_id.get(p["id"])
    if key:  # trang đã có: chỉ cập nhật token, giữ nguyên cài đặt
        existing[key].update({"token": p["access_token"], "name": p["name"]})
        status = "cập nhật token"
    else:
        key = slug(p["name"])
        while key in existing:
            key += "_2"
        existing[key] = {
            "name": p["name"], "id": p["id"], "token": p["access_token"],
            "enabled": can_post, "mode": config.FB_POST_MODE,
            "interval_min": config.FB_SCHEDULE_INTERVAL_MIN,
            "daily_limit": config.FB_DAILY_LIMIT, "caption_suffix": "", "first_comment": "",
            "niche": "", "audience": "", "tone": "", "post_times": [],
        }
        status = "thêm mới" + ("" if can_post else " (TẮT: không có quyền đăng)")
    print(f"  {key:<20} {p['name']}  -> {status}")

path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\nĐã ghi {path}. Giữ bí mật file này: ai có token đều đăng được lên trang của bạn.")
print("Xem lại: python -m app.post --list")
