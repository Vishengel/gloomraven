#!/bin/sh
# Puts the Pi's sound on the TV once the TV is on. PipeWire leaves out an HDMI port that had no TV when it looked, e.g.
# when the Pi started with the TV off or the TV went to standby, and doesn't look again by itself. Run by
# tv-sound.service as the desktop user, whose PipeWire plays the sounds and Spotify.
CHECK_SECONDS=5
RETRY_SECONDS=60  # Between two restarts, in case the TV is on but its port still gives no sound

tv_is_connected() {
  grep -qx connected /sys/class/drm/card*-HDMI-A-*/status 2>/dev/null
}

hdmi_sink() {
  pactl list short sinks 2>/dev/null | awk '$2 ~ /hdmi/ { print $2; exit }'
}

last_restart=0
while true; do
  if tv_is_connected && [ -z "$(hdmi_sink)" ] && [ $(($(date +%s) - last_restart)) -ge $RETRY_SECONDS ]; then
    echo "The TV is on but PipeWire has no HDMI port: restarting WirePlumber"
    last_restart=$(date +%s)
    systemctl --user restart wireplumber
    sleep 3
    if sink="$(hdmi_sink)" && [ -n "$sink" ]; then
      pactl set-default-sink "$sink" && echo "The sound goes to $sink"
    else
      echo "Still no HDMI port; trying again in $RETRY_SECONDS seconds"
    fi
  fi
  sleep $CHECK_SECONDS
done
