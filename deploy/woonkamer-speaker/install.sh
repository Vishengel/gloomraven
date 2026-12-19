#!/bin/sh
# Installs the Pi's Spotify speaker Woonkamer for the desktop user who runs it (the one whose PipeWire plays on the TV):
#   curl -fsSL https://raw.githubusercontent.com/Vishengel/gloomraven/master/deploy/woonkamer-speaker/install.sh | sh
set -e
SOURCE="https://raw.githubusercontent.com/Vishengel/gloomraven/master/deploy/woonkamer-speaker"
mkdir -p "$HOME/.local/bin" "$HOME/.config/systemd/user"
curl -fsSL "$SOURCE/woonkamer-speaker.sh" -o "$HOME/.local/bin/woonkamer-speaker"
chmod +x "$HOME/.local/bin/woonkamer-speaker"
cat > "$HOME/.config/systemd/user/woonkamer-speaker.service" <<UNIT
[Unit]
Description=Spotify speaker Woonkamer: Gloomraven's speaker page in a hidden Chromium
After=pipewire-pulse.service
Wants=pipewire-pulse.service

[Service]
ExecStart=$HOME/.local/bin/woonkamer-speaker
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable woonkamer-speaker.service
systemctl --user restart woonkamer-speaker.service
echo "Installed. Woonkamer shows up in the Spotify app within a minute, once Gloomraven is logged in to Spotify."
echo "Its log: journalctl --user -u woonkamer-speaker -f"
