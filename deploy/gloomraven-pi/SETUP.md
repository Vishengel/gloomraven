# Gloomhaven Secretariat and Gloomraven on the Raspberry Pi

One stack runs them on the same Pi:

- `ghs-server`: the [Gloomhaven Secretariat](https://github.com/Lurkars/gloomhavensecretariat) server, as the Docker
  image `gloomhavensecretariat/ghs-server`. Built for `linux/amd64` and `linux/arm64`, it serves the Secretariat app
  and its games on port 4569.
- `gloomraven`: built by GitHub Actions on every push to master (`ghcr.io/vishengel/gloomraven:latest`), so the Pi
  only needs this folder's `compose.yaml` and a `.env`, no clone of the repo. It starts after the two servers.
- `x-haven-server`: the X-Haven Assistant project's official headless server, as the Docker image
  `ghcr.io/tarmslitaren/x-haven-server`, on TCP port 4567. For a session played in X-Haven instead of Secretariat.

The stack is managed with [Dockge](https://github.com/louislam/dockge) (`http://<pi ip>:5001`, also as an Android
app), which keeps each stack in `/opt/stacks/<name>/`.

## 0. Requirements (check these first)

- A 64-bit Pi OS. Run `uname -m` on the Pi: it must print `aarch64`.
  `armv7l` means a 32-bit OS (or an old Pi 2 / Zero), and the published Secretariat image
  will not run. Pi 3, 4, 5 and Zero 2 W can all run 64-bit Raspberry Pi OS.
- Docker with the compose plugin:
  ```bash
  curl -fsSL https://get.docker.com | sh
  sudo usermod -aG docker $USER   # log out and back in afterwards
  docker compose version
  ```

## 1. Give the Pi a fixed address

Easiest and most robust: a **DHCP reservation** on your router. Find the Pi's
MAC address with `ip link show wlan0` (or `eth0` if wired), then in the
router's admin page reserve an address for it, e.g. `192.168.1.50`.
Reboot the Pi (or `sudo dhclient -r && sudo dhclient`) and check with
`hostname -I`.

Prefer wired Ethernet if possible: fewer drops mid-scenario.

(Alternative: a static IP on the Pi itself via `nmtui` on Bookworm. Then pick
an address outside the router's DHCP range so nothing else gets it.)

## 2. Create the stack

In Dockge: **+ Compose**, name it `gloomraven`, paste this folder's `compose.yaml`, and in the `.env` editor below it:

```
WIZ_BROADCAST_ADDRESS=192.168.178.255
GHS_CODE=party-people
```

- `WIZ_BROADCAST_ADDRESS`: the Pi's LAN broadcast address, shown as `brd` by `ip -4 addr`.
- `GHS_CODE`: the game code the players use in Secretariat (see step 4). Gloomraven doesn't start without it.
- Keep the name `gloomraven`: the data volume is named after the stack, so another name starts with an empty one.
- Pick the lights in the web UI. `LIGHTS` (see `.env.example`) is only used until a selection is saved there.

Without Dockge, the same by hand:

```bash
sudo mkdir -p /opt/stacks/gloomraven && cd /opt/stacks/gloomraven
sudo curl -fsSLO https://raw.githubusercontent.com/Vishengel/gloomraven/master/deploy/gloomraven-pi/compose.yaml
printf "WIZ_BROADCAST_ADDRESS=192.168.178.255\nGHS_CODE=party-people\n" | sudo tee .env
```

## 3. Start it

**Deploy** in Dockge, or `docker compose pull && docker compose up -d` in `/opt/stacks/gloomraven`. The logs are
in Dockge too; Gloomraven's should show "Received Secretariat game revision ..." once a game is open.

`restart: unless-stopped` brings both back after a reboot. Between campaigns you can stop the stack in Dockge and
start it again before the next session.

Quick check from another machine on the wifi:
```bash
nc -vz 192.168.1.50 4569     # or: Test-NetConnection 192.168.1.50 -Port 4569
```

The web UI is on `http://<pi ip>:4568`, from any PC or phone on the LAN. It has no login.

For Hue, change `command` in `compose.yaml` to `--sl_type hue --sl_ip <bridge ip>` and press the bridge's link
button just before the first start. The bridge login is kept in the `gloomraven-data` volume.

## 4. Connect the players

- On any device, open `http://192.168.1.50:4569` (the Pi's address; plain http, not the https site, which can't reach
  a server on the LAN). Install it as an app from the browser menu if you like.
- In Secretariat: menu → **Server**, host `192.168.1.50`, port `4569`, and the game code from `GHS_CODE`. The first
  code anyone uses becomes the group's game; everyone else enters the same code.
- For physical play, turn off what you do with cards in Settings (ability cards, character and monster modifier decks).
- Gloomraven follows that game: the scenario, the round, the elements and the turn order for the lights and the TV,
  and the campaign for the reminders in town. It only reads, it never changes the game.

## 5. Sound and Spotify over the TV

The Pi plays the sounds and Spotify over HDMI into the TV, mixed by PipeWire, which the Pi's desktop already runs
(as the user that logs in, uid 1000). Gloomraven's container reaches PipeWire on `127.0.0.1:4713`, so PipeWire
must listen there too. Once, as that user on the Pi:

```bash
mkdir -p ~/.config/pipewire/pipewire-pulse.conf.d
cat > ~/.config/pipewire/pipewire-pulse.conf.d/gloomraven-tcp.conf <<'CONF'
pulse.properties = {
    server.address = [ "unix:native" { address = "tcp:127.0.0.1:4713" client.access = "unrestricted" } ]
}
CONF
systemctl --user restart pipewire-pulse
ss -ltn | grep 4713   # should show 127.0.0.1:4713
```

Only the Pi itself can reach that port.

The sound goes to PipeWire's default sink, which must be the TV's HDMI port: check for the `*` in `wpctl status`,
and pick it with `wpctl set-default <its number>`. PipeWire remembers that. When the Pi started with the TV off, its
HDMI ports are off and the sound goes to the headphone jack: turn the TV on and run
`systemctl --user restart wireplumber`.

The Pi's Spotify speaker **Woonkamer** is the TV page itself, with Spotify's Web Playback SDK: it shows up in the
Spotify app while the TV page is open on the Pi. Pick it there once, and Gloomraven plays each phase's playlist on it.
The music goes softer while a sound plays. It needs the login's `streaming` permission: after an update that added
it, log in again with `docker exec -it gloomraven python -m gloomraven.music.authorize`. (A librespot speaker no
longer works: Spotify refuses it the songs' keys since the end of 2025.)

## Updating

**Update** in Dockge (pulls the latest images and restarts), or `docker compose pull && docker compose up -d` in
`/opt/stacks/gloomraven`.

- Secretariat: the server downloads the matching web app at startup, so the Pi needs internet then. Bump the
  `ghs-server` tag in `compose.yaml` to update both.
- Gloomraven: to go back to an earlier build, replace `latest` in `compose.yaml` with that commit's full hash.
  When `compose.yaml` itself changed in the repo, paste it into Dockge again.

## Playing in X-Haven instead

Gloomraven follows both apps: the one the table changed last leads the lights and the TV. The campaign reminders in
town only come from Secretariat.

- In the X-Haven app: Settings → connect as client, host `192.168.1.50`, port `4567`. Nobody needs to "host"; the
  first device to connect pushes its game state, the others then sync.
- All players' apps must speak the same protocol as the server. When the app updates, bump the `x-haven-server` tag
  in `compose.yaml` to the same version and **Update**.
- The X-Haven server keeps the game state in memory only. Restarting it forgets it, but the apps keep their own copy
  and the next action re-syncs.

## Things to know

- Secretariat's games are saved in the `gloomraven_ghs-data` volume, so they survive restarts and updates.
- Gloomraven uses the host network: WiZ discovery broadcasts on the LAN, which a bridge network can't reach.
  A host-network container can't look up other services by name, so it reaches the Secretariat server through
  the port published on the Pi, on `127.0.0.1:4569`.
- What you set in the web UI (light selection, names, settings) is saved in the `gloomraven_gloomraven-data`
  volume, as `light_selection.json` and `settings.json`. It survives updates and reboots; only
  `docker compose down -v` deletes it.
- Stopping the stack restores the lights to how they were before the game.
- To see which lights are found, outside the web UI: stop the stack, then in `/opt/stacks/gloomraven`
  `docker compose run --rm --no-deps gloomraven --list_lights --sl_type wiz`. Both use WiZ's UDP port, so not at the
  same time.
