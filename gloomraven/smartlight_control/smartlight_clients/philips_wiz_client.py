import asyncio
import logging
import threading
from typing import Any

from pywizlight import PilotBuilder, discovery, wizlight
from pywizlight.exceptions import WizLightError

from gloomraven.smartlight_control.light_color import WARM_WHITE_KELVIN, LightColor
from gloomraven.smartlight_control.smartlight_clients.config import CONFIG
from gloomraven.smartlight_control.smartlight_clients.smartlight_client import (
    AvailableLight,
    LightReadError,
    SmartlightClient,
    UnknownLightError,
)

logger = logging.getLogger(__name__)
logging.getLogger("pywizlight").setLevel(logging.INFO)


# Pilot fields that describe what a bulb shows and can be sent back as is. A bulb only reports the fields of its current
# mode: sceneId (+ speed) for a scene, temp for white, r/g/b/c/w for a colour
RESTORABLE_PILOT_FIELDS = ("dimming", "sceneId", "speed", "temp", "r", "g", "b", "c", "w")


# Pulsing a light alternates bright and dim white. Dimming instead of switching off avoids the bulbs' slow fade-out
PULSE_COUNT = 3
PULSE_STEP_DURATION = 0.4  # Seconds
PULSE_BRIGHT_PILOT = {"state": True, "r": 255, "g": 255, "b": 255, "dimming": 100}
PULSE_DIM_PILOT = {"state": True, "r": 255, "g": 255, "b": 255, "dimming": 10}


def _normalise_mac(mac: str) -> str:
    """WiZ bulbs report their MAC as lowercase hex without separators, e.g. a8bb50aabbcc."""
    return mac.lower().replace(":", "").replace("-", "")


def _describe_error(exc: Exception) -> str:
    """Name the type and original cause too, as pywizlight sometimes raises errors with an empty message."""
    cause = exc.__cause__
    return f"{exc!r} caused by {cause!r}" if cause else repr(exc)


def _get_pilot_params_to_restore(pilot: dict[str, Any]) -> dict[str, Any]:
    if not pilot.get("state"):
        return {"state": False}
    restorable_fields = {field: pilot[field] for field in RESTORABLE_PILOT_FIELDS if field in pilot}
    if restorable_fields.get("sceneId") == 0:
        # sceneId 0 means the bulb isn't showing a scene, and isn't a valid scene to set
        del restorable_fields["sceneId"]
    return {"state": True} | restorable_fields


class PhilipsWizClient(SmartlightClient):
    id_to_light_mapping: dict[int, wizlight]

    def __init__(self):
        super().__init__()
        self.light_macs: list[str] = []
        self._loop = None
        self._loop_thread = None
        self._start_event_loop_thread()
        self._run_async_threadsafe(self._discover_lights_on_network())
        logger.info("Smartlight client of type %s initialized", self.__class__.__name__)

    def _start_event_loop_thread(self):
        """Start a dedicated thread with an event loop for async operations."""
        self._loop_ready = threading.Event()

        def run_loop():
            # The default Proactor loop on Windows sometimes never closes pywizlight's discovery socket, which hangs
            # discovery forever. The selector loop doesn't have this problem and is the default on other platforms
            self._loop = asyncio.SelectorEventLoop()
            asyncio.set_event_loop(self._loop)
            self._loop_ready.set()
            try:
                self._loop.run_forever()
            finally:
                self._loop.close()

        self._loop_thread = threading.Thread(target=run_loop, daemon=True)
        self._loop_thread.start()
        self._loop_ready.wait()  # Wait until loop is ready

    def _run_async_threadsafe(self, coro):
        """Run async coroutine from any thread safely."""
        if self._loop is None:
            raise RuntimeError("Event loop not initialized")

        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result()

    async def _discover_lights_on_network(self):
        self.discovered_lights = await discovery.discover_lights(broadcast_space=CONFIG.wiz_broadcast_address)
        self.id_to_light_mapping = dict(enumerate(self._select_configured_lights(self.discovered_lights)))
        rooms_and_groups = await asyncio.gather(
            *(self._get_room_and_group_async(light) for light in self.discovered_lights)
        )
        self.room_and_group_by_mac = {
            light.mac: room_and_group
            for light, room_and_group in zip(self.discovered_lights, rooms_and_groups, strict=True)
        }

    @staticmethod
    async def _get_room_and_group_async(light: wizlight) -> tuple[str | None, str | None]:
        """Read the room and group the bulb was given in the WiZ app. Their names are only known to the WiZ cloud."""
        try:
            config = (await light.getBulbConfig())["result"]
        except (WizLightError, KeyError) as exc:
            logger.warning("Could not read the room of WiZ light at %s: %s", light.ip, _describe_error(exc))
            return None, None
        room = str(config["roomId"]) if config.get("roomId") else None
        # groupId is numbered per room, and 0 means the bulb is in no group
        group = f"{room}/{config['groupId']}" if room and config.get("groupId") else None
        return room, group

    def pulse_lights(self, light_keys: list[str]) -> None:
        macs = {_normalise_mac(key) for key in light_keys}
        lights = [light for light in self.discovered_lights if light.mac in macs]

        async def pulse():
            await asyncio.gather(*(self._pulse_light_async(light) for light in lights))

        self._run_async_threadsafe(pulse())

    async def _pulse_light_async(self, light: wizlight) -> None:
        state = await self._get_light_state_async(light)
        try:
            for _ in range(PULSE_COUNT):
                await light.send({"method": "setPilot", "params": PULSE_BRIGHT_PILOT})
                await asyncio.sleep(PULSE_STEP_DURATION)
                await light.send({"method": "setPilot", "params": PULSE_DIM_PILOT})
                await asyncio.sleep(PULSE_STEP_DURATION)
        except WizLightError as exc:
            logger.error("Failed to pulse WiZ light at %s: %s", light.ip, _describe_error(exc))
        if state is not None:
            await self._set_light_state_async(light, state)

    def select_lights(self, light_keys: list[str]) -> None:
        self.light_macs = [_normalise_mac(mac) for mac in light_keys]
        self.id_to_light_mapping = dict(enumerate(self._select_configured_lights(self.discovered_lights)))

    def _get_light_states(self, light_ids: list[int]) -> dict[int, dict[str, Any]]:
        async def get_states():
            return await asyncio.gather(
                *(self._get_light_state_async(self.id_to_light_mapping[light_id]) for light_id in light_ids)
            )

        states = self._run_async_threadsafe(get_states())
        return {light_id: state for light_id, state in zip(light_ids, states, strict=True) if state is not None}

    def _read_light_state(self, light_key: str) -> dict[str, Any]:
        mac = _normalise_mac(light_key)
        light = next((light for light in self.discovered_lights if light.mac == mac), None)
        if light is None:
            raise UnknownLightError(f"No WiZ light found with MAC address {light_key}")
        state = self._run_async_threadsafe(self._get_light_state_async(light))
        if state is None:
            raise LightReadError(f"Could not read the state of WiZ light {light_key} at {light.ip}")
        return state

    @staticmethod
    async def _get_light_state_async(light: wizlight) -> dict[str, Any] | None:
        try:
            # Newer pywizlight versions return one state per bulb head; regular bulbs only have one
            states = await light.updateState()
        except WizLightError as exc:
            logger.warning("Could not read the state of WiZ light at %s: %s", light.ip, _describe_error(exc))
            return None
        if not states or states[0] is None:
            logger.warning("WiZ light at %s returned no state", light.ip)
            return None
        return dict(states[0].pilotResult)

    def _set_light_states(self, light_states: dict[int, dict[str, Any]], transition_speed: int | None = None) -> None:
        async def set_states():
            await asyncio.gather(
                *(
                    self._set_light_state_async(self.id_to_light_mapping[light_id], pilot)
                    for light_id, pilot in light_states.items()
                )
            )

        self._run_async_threadsafe(set_states())

    @staticmethod
    async def _set_light_state_async(light: wizlight, pilot: dict[str, Any]) -> None:
        try:
            await light.send({"method": "setPilot", "params": _get_pilot_params_to_restore(pilot)})
        except WizLightError as exc:
            logger.error("Failed to restore the state of WiZ light at %s: %s", light.ip, _describe_error(exc))

    def _select_configured_lights(self, lights: list[wizlight]) -> list[wizlight]:
        if not self.light_macs:
            return lights

        mac_to_light = {_normalise_mac(light.mac): light for light in lights if light.mac}
        if missing_macs := set(self.light_macs) - set(mac_to_light):
            logger.warning("Configured WiZ lights not found on the network: %s", sorted(missing_macs))
        return [mac_to_light[mac] for mac in self.light_macs if mac in mac_to_light]

    def get_all_light_ids(self) -> list[int]:
        return list(self.id_to_light_mapping.keys())

    def rediscover_lights(self) -> None:
        self._run_async_threadsafe(self._discover_lights_on_network())

    def list_available_lights(self) -> list[AvailableLight]:
        selected_macs = {light.mac for light in self.id_to_light_mapping.values()}
        return [
            AvailableLight(
                key=light.mac,
                description=f"ip {light.ip}",
                selected=light.mac in selected_macs,
                room=self.room_and_group_by_mac[light.mac][0],
                group=self.room_and_group_by_mac[light.mac][1],
            )
            for light in self.discovered_lights
            if light.mac  # Always set by discovery
        ]

    def _get_color_from_state(self, state: dict[str, Any]) -> LightColor:
        if not state.get("state"):
            return LightColor(0, 0, 0, brightness=0)
        brightness = state.get("dimming", 100)
        if "r" in state:
            return LightColor(state["r"], state["g"], state["b"], brightness)
        # A white, or a scene whose colours can't be read: assume a warm white
        return LightColor.from_kelvin(state.get("temp") or WARM_WHITE_KELVIN, brightness)

    def set_light_colors(self, colors: dict[int, LightColor], transition_speed: int | None = None) -> None:
        async def set_colors():
            await asyncio.gather(
                *(
                    self._set_color_async(self.id_to_light_mapping[light_id], color)
                    for light_id, color in colors.items()
                    if light_id in self.id_to_light_mapping
                )
            )

        self._run_async_threadsafe(set_colors())

    @staticmethod
    async def _set_color_async(light: wizlight, color: LightColor) -> None:
        try:
            if color.is_off:
                await light.turn_off()
            else:
                # WiZ brightness is 0-255; the bulbs don't go below 10% anyway
                await light.turn_on(PilotBuilder(rgb=color.rgb, brightness=round(color.brightness / 100 * 255)))
        except WizLightError as exc:
            logger.error("Failed to change color for WiZ light at %s: %s", light.ip, _describe_error(exc))
