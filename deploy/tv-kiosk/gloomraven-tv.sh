#!/bin/sh
# Keeps the TV page open full screen, and opens it again when the browser stopped. While the phone's TV switch is Off
# the page is black, but stays open: it is also the Pi's Spotify speaker Woonkamer, for any app.
# Also brings the sound back to the TV when it is turned on: PipeWire drops the HDMI output while the TV is off.
# Runs in the Pi's desktop session; started by ~/.config/autostart/gloomraven-tv.desktop.
GLOOMRAVEN="${GLOOMRAVEN:-http://localhost:4568}"
PROFILE="$HOME/.cache/gloomraven-tv"  # A browser profile of its own, so it doesn't touch your normal Chromium
PIDFILE="$PROFILE/browser.pid"  # The browser's process group, so it and its helper processes close together
BROWSER="$(command -v chromium-browser || command -v chromium)"
TV_PORT="${TV_PORT:-HDMI-A-2}"  # The Pi's HDMI port with the TV on it: HDMI 1, furthest from the USB-C power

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
  # Points the profile at the Pi's Widevine, the DRM that the Spotify speaker needs; a new profile may not find it
  if [ -d /opt/WidevineCdm ]; then
    mkdir -p "$PROFILE/WidevineCdm"
    echo '{"Path":"/opt/WidevineCdm"}' > "$PROFILE/WidevineCdm/latest-component-updated-widevine-cdm"
  fi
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

tv_is_on() {
  grep -qx connected /sys/class/drm/card*-"$TV_PORT"/status 2>/dev/null
}

hdmi_sound_is_there() {
  wpctl status 2>/dev/null | grep -q '(HDMI)'
}

# PipeWire only looks for HDMI outputs when it starts, so once the TV is on it starts again, and sends the sound there
bring_sound_to_tv() {
  sleep 2  # The TV may still be waking up
  hdmi_sound_is_there && return
  systemctl --user restart wireplumber
  sleep 3
  sink="$(wpctl status | grep -oE '[0-9]+\. [^[]*\(HDMI\)' | head -1 | grep -oE '^[0-9]+')"
  [ -n "$sink" ] && wpctl set-default "$sink"
}

if [ -z "$BROWSER" ]; then
  echo "Chromium is not installed" >&2
  exit 1
fi
close_browser  # One left open by an earlier run of this script
tv_was_on=no
while true; do
  browser_runs || open_browser
  if tv_is_on; then
    [ "$tv_was_on" = no ] && bring_sound_to_tv
    tv_was_on=yes
  else
    tv_was_on=no
  fi
  sleep 3
done
