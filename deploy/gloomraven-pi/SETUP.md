# X-Haven server and Gloomraven on the Raspberry Pi

One stack runs both on the same Pi:

- `x-haven-server`: the X-Haven Assistant project's official headless server (a small Dart program, no GUI), as
  the Docker image `ghcr.io/tarmslitaren/x-haven-server`. Built for `linux/amd64` and `linux/arm64`, it listens
  on TCP port 4567.
- `gloomraven`: built by GitHub Actions on every push to master (`ghcr.io/vishengel/gloomraven:latest`), so the Pi
  only needs this folder's `compose.yaml` and a `.env`, no clone of the repo. It starts after the X-Haven server.

The stack is managed with [Dockge](https://github.com/louislam/dockge) (`http://<pi ip>:5001`, also as an Android
app), which keeps each stack in `/opt/stacks/<name>/`.

## 0. Requirements (check these first)

- A 64-bit Pi OS. Run `uname -m` on the Pi: it must print `aarch64`.
  `armv7l` means a 32-bit OS (or an old Pi 2 / Zero), and the published X-Haven image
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
```

- `WIZ_BROADCAST_ADDRESS`: the Pi's LAN broadcast address, shown as `brd` by `ip -4 addr`.
- Keep the name `gloomraven`: the data volume is named after the stack, so another name starts with an empty one.
- Pick the lights in the web UI. `LIGHTS` (see `.env.example`) is only used until a selection is saved there.

Without Dockge, the same by hand:

```bash
sudo mkdir -p /opt/stacks/gloomraven && cd /opt/stacks/gloomraven
sudo curl -fsSLO https://raw.githubusercontent.com/Vishengel/gloomraven/master/deploy/gloomraven-pi/compose.yaml
echo "WIZ_BROADCAST_ADDRESS=192.168.178.255" | sudo tee .env
```

## 3. Start it

**Deploy** in Dockge, or `docker compose pull && docker compose up -d` in `/opt/stacks/gloomraven`. The logs are
in Dockge too; the X-Haven server's should show "Starting Server" / "Server Online".

`restart: unless-stopped` brings both back after a reboot. Between campaigns you can stop the stack in Dockge and
start it again before the next session.

Quick check from another machine on the wifi:
```bash
nc -vz 192.168.1.50 4567     # or: Test-NetConnection 192.168.1.50 -Port 4567
```

The web UI is on `http://<pi ip>:4568`, from any PC or phone on the LAN. It has no login.

For Hue, change `command` in `compose.yaml` to `--sl_type hue --sl_ip <bridge ip>` and press the bridge's link
button just before the first start. The bridge login is kept in the `gloomraven-data` volume.

## 4. Connect the players

In the X-Haven app: Settings → connect as client, enter `192.168.1.50`
and port `4567`. Nobody needs to "host" any more; every device is a client.
The first device to connect pushes its game state; others then sync.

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

PipeWire turns an HDMI port off when the TV was off as it started, and then plays on the headphone jack. So give it
a fixed sink on the TV's port, HDMI 1 (furthest from the USB-C power), which also works when the TV was off:

```bash
mkdir -p ~/.config/pipewire/pipewire.conf.d
cat > ~/.config/pipewire/pipewire.conf.d/gloomraven-tv.conf <<'CONF'
context.objects = [
    { factory = adapter
        args = {
            factory.name = api.alsa.pcm.sink
            node.name = "tv-hdmi"
            node.description = "TV (HDMI)"
            media.class = "Audio/Sink"
            api.alsa.path = "default:CARD=vc4hdmi1"
            audio.rate = 48000
            audio.channels = 2
            audio.position = [ FL FR ]
            priority.session = 2000
            priority.driver = 2000
        }
    }
]
CONF
systemctl --user restart pipewire pipewire-pulse wireplumber
wpctl status   # "TV (HDMI)" should have the * of the default sink; else: wpctl set-default <its number>
```

The Spotify speaker **Woonkamer** is a stack of its own, for any app: in Dockge, **+ Compose**, name it
`woonkamer-speaker`, paste `deploy/woonkamer-speaker/compose.yaml` and **Deploy**. Pick Woonkamer in the Spotify app
once, and Gloomraven plays each phase's playlist on it. The music goes softer while a sound plays.

## Updating

**Update** in Dockge (pulls the latest images and restarts), or `docker compose pull && docker compose up -d` in
`/opt/stacks/gloomraven`.

- X-Haven: all players' apps must speak the same protocol as the server. When the app updates, bump the
  `x-haven-server` tag in `compose.yaml` to the same version (edit the stack in Dockge) and **Update**.
- Gloomraven: to go back to an earlier build, replace `latest` in `compose.yaml` with that commit's full hash.
  When `compose.yaml` itself changed in the repo, paste it into Dockge again.

## Moving from the separate `x-haven` stack

Before this, X-Haven ran in its own `x-haven` stack. In Dockge, **Delete** that stack first (the new one uses the
same container name), then edit the `gloomraven` stack, paste this `compose.yaml`, keep the `.env` and **Deploy**.
No data needs moving: Gloomraven keeps its volume because the stack name stays `gloomraven`, and the X-Haven
server keeps no data.

## Trying Gloomhaven Secretariat

The stack also runs a [Gloomhaven Secretariat](https://github.com/Lurkars/gloomhavensecretariat) server on port
4569, to try it next to X-Haven. Gloomraven doesn't follow it yet; the lights still follow X-Haven.

- On any device, open `http://192.168.1.50:4569` (the Pi's address; plain http, not the https site, which can't reach
  a server on the LAN). Install it as an app from the browser menu if you like.
- In Secretariat: menu → **Server**, host `192.168.1.50`, port `4569`, and a game code. The first code anyone uses
  becomes the group's game; everyone else enters the same code.
- For physical play, turn off what you do with cards in Settings (ability cards, character and monster modifier decks).
- Games are saved in the `gloomraven_ghs-data` volume, so unlike X-Haven they survive restarts.
- The server downloads the matching web app at startup, so the Pi needs internet then. Bump the image tag in
  `compose.yaml` to update both.

## Things to know

- The X-Haven server keeps the game state in memory only. Restarting the container
  forgets it, but the apps keep their own copy and the next action re-syncs.
- The X-Haven server log shows an IPv6 address as "connect to" IP; ignore it and use
  the Pi's reserved IPv4 address.
- Gloomraven uses the host network: WiZ discovery broadcasts on the LAN, which a bridge network can't reach.
  A host-network container can't look up other services by name, so it reaches the X-Haven server through
  the port published on the Pi, on `127.0.0.1:4567`.
- What you set in the web UI (light selection, names, settings) is saved in the `gloomraven_gloomraven-data`
  volume, as `light_selection.json` and `settings.json`. It survives updates and reboots; only
  `docker compose down -v` deletes it.
- Stopping the stack restores the lights to how they were before the game.
- To see which lights are found, outside the web UI: stop the stack, then in `/opt/stacks/gloomraven`
  `docker compose run --rm --no-deps gloomraven --list_lights --sl_type wiz`. Both use WiZ's UDP port, so not at the
  same time.
