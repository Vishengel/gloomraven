import colorsys
import logging
from typing import Any

from phue import Bridge, Light, PhueException

from gloomraven.smartlight_control.light_color import WARM_WHITE_KELVIN, LightColor
from gloomraven.smartlight_control.smartlight_clients.smartlight_client import (
    AvailableLight,
    LightReadError,
    SmartlightClient,
    UnknownLightError,
)

logger = logging.getLogger(__name__)

HUE_MAX = 65535  # The bridge's hue range is 0-65535, where 65535 is red again
SAT_MAX = 254
BRI_MAX = 254

# The state fields that set the light's colour, for each colour mode the bridge reports
COLOR_MODE_FIELDS = {"hs": ("hue", "sat"), "ct": ("ct",), "xy": ("xy",)}


def _get_hue_params_for_color(color: LightColor) -> dict[str, Any]:
    if color.is_off:
        return {"on": False}
    hue, saturation, _ = colorsys.rgb_to_hsv(*(channel / 255 for channel in color.rgb))
    return {
        "on": True,  # A light has to be on to change its color
        "hue": round(hue * HUE_MAX),
        "sat": round(saturation * SAT_MAX),
        "bri": max(1, round(color.brightness / 100 * BRI_MAX)),
    }


def _get_rgb_for_xy(x: float, y: float) -> tuple[float, float, float]:
    """Convert CIE xy at full luminance to sRGB (0-1), as Philips documents for its bridge."""
    big_y = 1.0
    big_x = big_y / y * x if y else 0.0
    big_z = big_y / y * (1 - x - y) if y else 0.0
    linear = (
        big_x * 1.656492 - big_y * 0.354851 - big_z * 0.255038,
        -big_x * 0.707196 + big_y * 1.655397 + big_z * 0.036152,
        big_x * 0.051713 - big_y * 0.121364 + big_z * 1.011530,
    )
    gamma = [12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in (max(c, 0) for c in linear)]
    peak = max(*gamma, 1e-6)
    return gamma[0] / peak, gamma[1] / peak, gamma[2] / peak


def _get_state_params_to_restore(state: dict[str, Any]) -> dict[str, Any]:
    if not state.get("on"):
        return {"on": False}
    color_fields = COLOR_MODE_FIELDS.get(state.get("colormode", ""), ())
    return {"on": True} | {field: state[field] for field in ("bri", *color_fields) if field in state}


class PhilipsHueClient(SmartlightClient):
    def __init__(self, bridge_ip: str):
        super().__init__()
        self.bridge_ip = bridge_ip
        self.light_names: list[str] = []
        self.bridge = Bridge(self.bridge_ip)
        self.bridge.connect()

        logger.info(
            "Smartlight client of type %s initialized with bridge ip %s",
            self.__class__.__name__,
            self.bridge_ip,
        )

    def _get_lights_by_name(self) -> dict[str, Light]:
        """Get the lights on the bridge. Raises PhueException or OSError when it can't be reached."""
        lights = self.bridge.get_light_objects("name")
        return lights if isinstance(lights, dict) else {}

    def _get_light_states(self, light_ids: list[int]) -> dict[int, dict[str, Any]]:
        try:
            # One request for all lights; the bridge keys them by id as a string
            all_lights = self.bridge.get_light()
        except (PhueException, OSError) as exc:
            logger.warning("Could not read the state of the Hue lights, they won't be restored: %r", exc)
            return {}
        return {light_id: all_lights[str(light_id)]["state"] for light_id in light_ids if str(light_id) in all_lights}

    def _read_light_state(self, light_key: str) -> dict[str, Any]:
        try:
            name_to_light = self._get_lights_by_name()
            if light_key not in name_to_light:
                raise UnknownLightError(f"No Hue light found named {light_key}")
            return self.bridge.get_light(name_to_light[light_key].light_id)["state"]
        except (PhueException, OSError, KeyError) as exc:
            logger.warning("Could not read the state of Hue light %s: %r", light_key, exc)
            raise LightReadError(
                f"Could not read the state of Hue light {light_key}. See the logs for the details"
            ) from exc

    def _set_light_states(self, light_states: dict[int, dict[str, Any]]) -> None:
        for light_id, state in light_states.items():
            try:
                self.bridge.set_light(light_id, _get_state_params_to_restore(state))
            except (PhueException, OSError) as exc:
                logger.error("Failed to restore the state of Hue light %s: %r", light_id, exc)

    def get_all_light_ids(self) -> list[int]:
        """Get the IDs of the configured lights, or of all lights if none are configured."""
        try:
            name_to_light = self._get_lights_by_name()
        except (PhueException, OSError) as exc:
            logger.error("Failed to get lights from Philips Hue bridge: %r", exc)
            return []

        if not self.light_names:
            return [light.light_id for light in name_to_light.values()]

        if missing_names := set(self.light_names) - set(name_to_light):
            logger.warning("Configured Hue lights not found on the bridge: %s", sorted(missing_names))
        return [name_to_light[name].light_id for name in self.light_names if name in name_to_light]

    def select_lights(self, light_keys: list[str]) -> None:
        self.light_names = light_keys

    def pulse_lights(self, light_keys: list[str]) -> None:
        try:
            name_to_light = self._get_lights_by_name()
            light_ids = [name_to_light[name].light_id for name in light_keys if name in name_to_light]
            # One "breathe" cycle, after which the bridge puts the light back as it was
            self.bridge.set_light(light_ids, {"alert": "select"})
        except (PhueException, OSError) as exc:
            logger.error("Failed to pulse Hue lights %s: %r", light_keys, exc)

    def rediscover_lights(self) -> None:
        pass  # The bridge keeps track of its lights, and they're read from it every time

    def list_available_lights(self) -> list[AvailableLight]:
        try:
            name_to_light = self._get_lights_by_name()
        except (PhueException, OSError) as exc:
            logger.error("Failed to get lights from Philips Hue bridge: %r", exc)
            return []
        return [
            AvailableLight(
                key=name,
                description=f"id {light.light_id}",
                selected=not self.light_names or name in self.light_names,
            )
            for name, light in name_to_light.items()
        ]

    def _get_color_from_state(self, state: dict[str, Any]) -> LightColor:
        if not state.get("on"):
            return LightColor(0, 0, 0, brightness=0)
        brightness = round(state.get("bri", BRI_MAX) / BRI_MAX * 100)
        color_mode = state.get("colormode")
        if color_mode == "hs":
            rgb = colorsys.hsv_to_rgb(state["hue"] / HUE_MAX, state["sat"] / SAT_MAX, 1)
        elif color_mode == "xy":
            rgb = _get_rgb_for_xy(*state["xy"])
        elif color_mode == "ct":
            return LightColor.from_kelvin(round(1_000_000 / state["ct"]), brightness)  # ct is in mireds
        else:
            return LightColor.from_kelvin(WARM_WHITE_KELVIN, brightness)
        red, green, blue = (round(channel * 255) for channel in rgb)
        return LightColor(red, green, blue, brightness)

    def set_light_colors(self, colors: dict[int, LightColor]) -> None:
        for light_id, color in colors.items():
            try:
                self.bridge.set_light(light_id, _get_hue_params_for_color(color))
            except (PhueException, OSError) as exc:
                logger.error("Failed to change the color of Hue light %s: %s", light_id, exc)
