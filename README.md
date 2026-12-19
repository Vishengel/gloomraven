# Gloomraven

Sets the mood at the Gloomhaven table. Gloomraven follows the game in
[Gloomhaven Secretariat](https://github.com/Lurkars/gloomhavensecretariat) or
[X-Haven Assistant](https://github.com/Tarmslitaren/FrosthavenAssistant) through their servers, and:

- shows the active elements on WiZ or Philips Hue smart lights, over a light scene per game phase or scenario,
- plays a Spotify playlist per game phase.

The game phase is picked in Gloomraven's web UI, on port 4568.

## Running it

Needs [uv](https://docs.astral.sh/uv/) and a Secretariat or X-Haven server to connect to. Copy `.env.example` to
`.env` first.

```shell
uv sync
uv run python -m gloomraven.main --ghs_ip <Secretariat server IP> --ghs_code <game code> --sl_type wiz
uv run python -m gloomraven.main --gl_ip <X-Haven server IP> --sl_type wiz  # Or X-Haven
uv run python -m gloomraven.main --help  # All options
```

Leave out `--sl_type` to run without lights. For Spotify, see `.env.example`.

On the Raspberry Pi it runs in Docker, next to the Secretariat server: see [deploy/gloomraven-pi/SETUP.md](deploy/gloomraven-pi/SETUP.md).

## Developing

```shell
uv run pre-commit install  # Once
uv run pytest
uv run ruff check . && uv run ruff format . && uv run pyrefly check
```

GitHub Actions runs the same checks on every push, and only builds the Docker image for master when they pass.

## Credits

- Raven icon: "Raven" by [Lorc](https://lorcblog.blogspot.com), from [game-icons.net](https://game-icons.net/1x1/lorc/raven.html), licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
