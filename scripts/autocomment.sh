#!/usr/bin/env bash
# Chạy nền (macOS, launchd): tự đăng tiếp video trong hàng chờ khi tới lượt + tự bình luận link.
#
#   bash scripts/autocomment.sh install     # bật: chạy nền mỗi 15 phút, kể cả sau khi khởi động lại máy
#   bash scripts/autocomment.sh status      # xem đang chạy không + log gần nhất
#   bash scripts/autocomment.sh run         # chạy thử 1 lần ngay
#   bash scripts/autocomment.sh uninstall   # tắt
set -euo pipefail

LABEL="com.fbvideoai.autocomment"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$ROOT/output/autocomment.log"
INTERVAL_MIN="${INTERVAL_MIN:-15}"
DOMAIN="gui/$(id -u)"

need_py() {
  [ -x "$PY" ] || { echo "Không thấy $PY. Chạy bash scripts/setup_mac.sh trước."; exit 1; }
}

protected_warning() {
  case "$ROOT" in
    "$HOME/Desktop"*|"$HOME/Documents"*|"$HOME/Downloads"*)
      echo ""
      echo "CẢNH BÁO: dự án đang nằm trong $(dirname "$ROOT" | sed "s|$HOME/||")."
      echo "macOS CHẶN tác vụ chạy nền đọc thư mục Desktop/Documents/Downloads, nên bình luận tự động sẽ không chạy."
      echo "Cách sửa (chọn 1):"
      echo "  a) Chuyển dự án ra thư mục nhà rồi cài lại:"
      echo "       mv \"$ROOT\" ~/fb-video-ai && cd ~/fb-video-ai && rm -rf .venv && bash scripts/setup_mac.sh"
      echo "       bash scripts/autocomment.sh install"
      echo "  b) System Settings > Privacy & Security > Full Disk Access > bấm + > Cmd+Shift+G, dán:"
      echo "       $(readlink -f "$PY" 2>/dev/null || echo "$PY")"
      echo ""
      ;;
  esac
}

case "${1:-}" in
  install)
    need_py
    protected_warning
    mkdir -p "$HOME/Library/LaunchAgents" "$ROOT/output"
    cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>-m</string>
    <string>app.post</string>
    <string>--auto</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>StartInterval</key><integer>$((INTERVAL_MIN * 60))</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PYTHONUNBUFFERED</key><string>1</string>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
</dict>
</plist>
EOF
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    launchctl bootstrap "$DOMAIN" "$PLIST" 2>/dev/null || launchctl load -w "$PLIST"
    echo "Đã bật: mỗi $INTERVAL_MIN phút tự đăng hàng chờ + bình luận link."
    echo "Log: $LOG"
    echo "Lưu ý: máy phải đang mở (không ngủ). Máy ngủ thì bình luận sẽ được đăng ngay khi máy thức dậy."
    ;;
  uninstall)
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || launchctl unload -w "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Đã tắt tự động bình luận."
    ;;
  status)
    if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
      echo "Đang chạy (mỗi $(( $(/usr/libexec/PlistBuddy -c 'Print :StartInterval' "$PLIST") / 60 )) phút)."
    else
      echo "Chưa bật. Bật bằng: bash scripts/autocomment.sh install"
    fi
    [ -f "$LOG" ] && { echo "--- 15 dòng log gần nhất ---"; tail -n 15 "$LOG"; }
    if [ -f "$LOG" ] && grep -q "Operation not permitted" "$LOG"; then protected_warning; fi
    case "$ROOT" in "$HOME/Desktop"*|"$HOME/Documents"*|"$HOME/Downloads"*) [ -f "$LOG" ] || protected_warning;; esac
    echo "Xem từng bài đã bình luận chưa: $PY -m app.post --comment-status --verify"
    ;;
  run)
    need_py
    cd "$ROOT" && "$PY" -m app.post --auto
    ;;
  *)
    sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'
    ;;
esac
