"""
Gloomraven's data for a playlist, as YAML at the end of its description: "Town music {gloomraven: {tags: [Zelda]}}".

Spotify keeps a description to one line, so the YAML is in flow style. A playlist with "Gloomraven" in its name or
description, so also one with this YAML, can be picked in the web UI.
"""

import html
import logging
import re

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

GLOOMRAVEN_MARKER = "gloomraven"
# The YAML at the end of the description
_YAML_PATTERN = re.compile(r"\s*\{\s*gloomraven\s*:.*\}\s*$", re.IGNORECASE)


class PlaylistData(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)  # Typed as {tags: [2]}, read as "2"

    tags: list[str] = Field(default_factory=list)


class _DescriptionYaml(BaseModel):
    gloomraven: PlaylistData = Field(default_factory=PlaylistData)


def is_gloomraven_playlist(name: str, description: str) -> bool:
    return GLOOMRAVEN_MARKER in f"{name} {_unescape(description)}".casefold()


def read_tags(description: str) -> list[str]:
    match = _YAML_PATTERN.search(_unescape(description))
    if match is None:
        return []
    try:
        data = yaml.safe_load(match.group().strip())
        # The key may be typed in any case, like the marker
        data = {key.casefold(): value for key, value in data.items()} if isinstance(data, dict) else data
        return _DescriptionYaml.model_validate(data).gloomraven.tags
    except (yaml.YAMLError, AttributeError, ValidationError) as exc:
        logger.warning("Ignoring the Gloomraven YAML in playlist description %r: %s", description, exc)
        return []


def write_tags(description: str, tags: list[str]) -> str:
    """Return the description with Gloomraven's YAML and these tags at its end, replacing the YAML it had."""
    text = _YAML_PATTERN.sub("", _unescape(description)).strip()
    data = _DescriptionYaml(gloomraven=PlaylistData(tags=tags)).model_dump()
    yaml_text = yaml.safe_dump(data, default_flow_style=True, allow_unicode=True, width=1000).strip()
    return f"{text} {yaml_text}" if text else yaml_text


def _unescape(description: str) -> str:
    # Spotify returns descriptions HTML-escaped, e.g. &#x2F; for /
    return html.unescape(description)
