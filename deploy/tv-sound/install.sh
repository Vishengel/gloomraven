#!/bin/sh
# Installs the TV sound watcher for the desktop user who runs it (the one whose PipeWire plays on the TV):
#   curl -fsSL https://raw.githubusercontent.com/Vishengel/gloomraven/master/deploy/tv-sound/install.sh | sh
# Then the sound finds the TV by itself within a few seconds of turning it on.
set -e
SOURCE="${SOURCE:-https://raw.githubusercontent.com/Vishengel/gloomraven/master/deploy/tv-sound}"
mkdir -p "$HOME/.local/bin" "$HOME/.config/systemd/user"
curl -fsSL "$SOURCE/tv-sound.sh" -o "$HOME/.local/bin/tv-sound"
chmod +x "$HOME/.local/bin/tv-sound"
cat > "$HOME/.config/systemd/user/tv-sound.service" <<UNIT
[Unit]
Description=Puts the sound on the TV once the TV is on
After=pipewire-pulse.service wireplumber.service

[Service]
ExecStart=$HOME/.local/bin/tv-sound
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
UNIT
systemctl --user daemon-reload
systemctl --user enable tv-sound.service
systemctl --user restart tv-sound.service
echo "Installed. Its log: journalctl --user -u tv-sound -f"
