import math
from dataclasses import dataclass
from typing import Self

WARM_WHITE_KELVIN = 2700  # What a bulb is assumed to show when its colour can't be read, e.g. in a scene


@dataclass(frozen=True)
class LightColor:
    """A colour as a light shows it. Brightness is separate from the colour, so (255, 0, 0) at 50 is a dim red."""

    red: int  # 0-255
    green: int  # 0-255
    blue: int  # 0-255
    brightness: int  # Percentage, 0 is off

    @classmethod
    def from_hex(cls, hex_color: str, brightness: int) -> Self:
        """:param hex_color: A colour like #ff8800, as the web UI's colour picker gives it."""
        value = int(hex_color.removeprefix("#"), 16)
        return cls(red=value >> 16 & 255, green=value >> 8 & 255, blue=value & 255, brightness=brightness)

    @classmethod
    def from_kelvin(cls, kelvin: int, brightness: int) -> Self:
        """Approximate a white of this colour temperature in RGB (Tanner Helland's fit of the black body curve)."""
        temperature = min(max(kelvin, 1000), 40000) / 100
        if temperature <= 66:
            red = 255.0
            green = 99.4708025861 * math.log(temperature) - 161.1195681661
            blue = 0.0 if temperature <= 19 else 138.5177312231 * math.log(temperature - 10) - 305.0447927307
        else:
            red = 329.698727446 * (temperature - 60) ** -0.1332047592
            green = 288.1221695283 * (temperature - 60) ** -0.0755148492
            blue = 255.0
        return cls(red=_to_channel(red), green=_to_channel(green), blue=_to_channel(blue), brightness=brightness)

    @property
    def is_off(self) -> bool:
        return self.brightness <= 0 or max(self.red, self.green, self.blue) == 0

    @property
    def rgb(self) -> tuple[int, int, int]:
        return self.red, self.green, self.blue

    def to_hex(self) -> str:
        """Give the colour without its brightness, like #ff8800, as the web UI's colour picker takes it."""
        return f"#{self.red:02x}{self.green:02x}{self.blue:02x}"

    def with_brightness(self, brightness: int) -> "LightColor":
        return LightColor(self.red, self.green, self.blue, min(max(brightness, 0), 100))

    def blend_towards(self, target: "LightColor", fraction: float) -> "LightColor":
        """Move a fraction (0-1) of the way towards the target colour and brightness."""
        if self.is_off:
            # An off light has no colour of its own to keep, so it only fades in
            return target.with_brightness(round(target.brightness * fraction))
        return LightColor(
            red=_to_channel(self.red + (target.red - self.red) * fraction),
            green=_to_channel(self.green + (target.green - self.green) * fraction),
            blue=_to_channel(self.blue + (target.blue - self.blue) * fraction),
            brightness=round(self.brightness + (target.brightness - self.brightness) * fraction),
        )


def mix_colors(colors: list[LightColor]) -> LightColor:
    """Average colours as light mixes, e.g. red and blue give purple. Raises ValueError for no colours."""
    if not colors:
        raise ValueError("Need at least one colour to mix")
    n_colors = len(colors)
    red = sum(color.red for color in colors) / n_colors
    green = sum(color.green for color in colors) / n_colors
    blue = sum(color.blue for color in colors) / n_colors
    # Averaging dulls the colour, so scale it back up until the strongest channel is full again
    scale = 255 / max(red, green, blue, 1)
    return LightColor(
        red=_to_channel(red * scale),
        green=_to_channel(green * scale),
        blue=_to_channel(blue * scale),
        brightness=max(color.brightness for color in colors),
    )


def _to_channel(value: float) -> int:
    return min(max(round(value), 0), 255)
