#!/bin/sh
# Opens the TV page full screen while Gloomraven asks for it, and closes it again when the phone picks Off or
# Gloomraven stops. Runs in the Pi's desktop session; started by ~/.config/autostart/gloomraven-tv.desktop.
GLOOMRAVEN="${GLOOMRAVEN:-http://localhost:4568}"
PROFILE="$HOME/.cache/gloomraven-tv"  # A browser profile of its own, so it doesn't touch your normal Chromium
PIDFILE="$PROFILE/browser.pid"  # The browser's process group, so it and its helper processes close together
BROWSER="$(command -v chromium-browser || command -v chromium)"

# Started over SSH there is no desktop in the environment: then use the one on the Pi's screen
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
if [ -z "$WAYLAND_DISPLAY" ] && [ -z "$DISPLAY" ]; then
  WAYLAND_DISPLAY="$(ls "$XDG_RUNTIME_DIR" 2>/dev/null | grep -m1 '^wayland-[0-9]*$')"
  export WAYLAND_DISPLAY DISPLAY=:0
fi

browser_runs() {
  [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null
}

open_browser() {
  mkdir -p "$PROFILE"
  # setsid: a session of its own, whose id the inner shell writes down before it becomes the browser
  setsid sh -c 'echo $$ > "$0"; exec "$@"' "$PIDFILE" "$BROWSER" --kiosk --user-data-dir="$PROFILE" \
    --password-store=basic --noerrdialogs --disable-infobars --disable-session-crashed-bubble --no-first-run \
    --check-for-update-interval=31536000 --autoplay-policy=no-user-gesture-required --ozone-platform-hint=auto \
    "$GLOOMRAVEN/tv" >/dev/null 2>&1 &
  sleep 1
}

close_browser() {
  [ -f "$PIDFILE" ] && kill -TERM "-$(cat "$PIDFILE")" 2>/dev/null
  rm -f "$PIDFILE"
}

if [ -z "$BROWSER" ]; then
  echo "Chromium is not installed" >&2
  exit 1
fi
close_browser  # One left open by an earlier run of this script
while true; do
  # The status is JSON; "tv_screen":"off" (or no answer) means no browser
  screen="$(curl -fsS --noproxy '*' --max-time 3 "$GLOOMRAVEN/api/status" 2>/dev/null \
    | grep -o '"tv_screen":"[a-z]*"' | cut -d'"' -f4)"
  if [ -n "$screen" ] && [ "$screen" != "off" ]; then
    browser_runs || open_browser
  elif browser_runs; then
    close_browser
  fi
  sleep 3
done
