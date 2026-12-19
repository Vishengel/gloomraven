#!/bin/sh
# Keeps the Pi's Spotify speaker Woonkamer open in a hidden Chromium, apart from the TV screen, so the speaker is there
# whenever the Pi runs. Its sound goes through the desktop user's PipeWire. Run by woonkamer-speaker.service.
GLOOMRAVEN="${GLOOMRAVEN:-http://localhost:4568}"
PROFILE="$HOME/.cache/woonkamer-speaker"  # A browser profile of its own, so it doesn't touch the TV page's or yours
BROWSER="$(command -v chromium-browser || command -v chromium)"

if [ -z "$BROWSER" ]; then
  echo "Chromium is not installed" >&2
  exit 1
fi
# Chromium finds the Pi's Widevine (package libwidevinecdm0) through this file; without it Spotify won't play
mkdir -p "$PROFILE/WidevineCdm"
echo '{"Path":"/opt/WidevineCdm"}' > "$PROFILE/WidevineCdm/latest-component-updated-widevine-cdm"

# Wait for Gloomraven, e.g. right after the Pi booted
until curl -fsS --noproxy '*' --max-time 3 -o /dev/null "$GLOOMRAVEN/speaker"; do
  sleep 5
done
exec "$BROWSER" --headless=new --user-data-dir="$PROFILE" --password-store=basic --no-first-run \
  --check-for-update-interval=31536000 --autoplay-policy=no-user-gesture-required "$GLOOMRAVEN/speaker"
