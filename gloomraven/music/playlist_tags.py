"""
Tags in a playlist's description, as YAML at its end: "Music for town. {tags: [Zelda, Calm]}".

Spotify keeps a description to one line, so the YAML is in flow style.
"""

import html
import logging
import re

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

logger = logging.getLogger(__name__)

# The YAML at the end of the description, with or without the braces around it
_TAGS_PATTERN = re.compile(r"\s*\{?\s*tags\s*:\s*\[.*\]\s*\}?\s*$")


class PlaylistTags(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)  # Typed as {tags: [2]}, read as "2"

    tags: list[str]


def read_tags(description: str) -> list[str]:
    match = _TAGS_PATTERN.search(_unescape(description))
    if match is None:
        return []
    yaml_text = match.group().strip()
    if not yaml_text.startswith("{"):
        yaml_text = f"{{{yaml_text}}}"
    try:
        return PlaylistTags.model_validate(yaml.safe_load(yaml_text)).tags
    except (yaml.YAMLError, ValidationError) as exc:
        logger.warning("Ignoring the tags in playlist description %r: %s", description, exc)
        return []


def write_tags(description: str, tags: list[str]) -> str:
    """Return the description with these tags at its end, replacing the tags it had. No tags removes them."""
    text = _TAGS_PATTERN.sub("", _unescape(description)).strip()
    if not tags:
        return text
    tags_yaml = yaml.safe_dump(
        PlaylistTags(tags=tags).model_dump(), default_flow_style=True, allow_unicode=True, width=1000
    ).strip()
    return f"{text} {tags_yaml}" if text else tags_yaml


def _unescape(description: str) -> str:
    # Spotify returns descriptions HTML-escaped, e.g. &#x2F; for /
    return html.unescape(description)
