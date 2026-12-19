#!/bin/sh
# Installs the TV kiosk for the user who runs it, on a Raspberry Pi with the desktop:
#   curl -fsSL https://raw.githubusercontent.com/Vishengel/gloomraven/master/deploy/tv-kiosk/install.sh | sh
# It starts with the desktop and keeps the TV page open; the TV switch on the phone picks what it shows.
set -e
SOURCE="https://raw.githubusercontent.com/Vishengel/gloomraven/master/deploy/tv-kiosk"
mkdir -p "$HOME/.local/bin" "$HOME/.config/autostart"
curl -fsSL "$SOURCE/gloomraven-tv.sh" -o "$HOME/.local/bin/gloomraven-tv"
chmod +x "$HOME/.local/bin/gloomraven-tv"
cat > "$HOME/.config/autostart/gloomraven-tv.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Gloomraven TV
Comment=Shows the Gloomraven TV page while the phone asks for it
Exec=$HOME/.local/bin/gloomraven-tv
DESKTOP
# Start it now as well, so no reboot is needed
pkill -f "$HOME/.local/bin/gloomraven-tv" 2>/dev/null || true
nohup "$HOME/.local/bin/gloomraven-tv" >/dev/null 2>&1 &
echo "Installed. Pick Game under The TV on the phone's Table tab to show the game."
echo "To stop the screen going blank during a session: sudo raspi-config nonint do_blanking 1"
