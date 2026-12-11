import pytest
from phue import Light, PhueException

from gloomraven.smartlight_control.smartlight_clients.philips_hue_client import PhilipsHueClient
from gloomraven.smartlight_control.smartlight_clients.smartlight_client import LightReadError

LONG_DETAIL = "Bridge at 192.168.1.2 timed out after 10 seconds while reading /api/abcdef/lights"


def _raise_unreachable_bridge() -> dict[str, Light]:
    raise PhueException(1, LONG_DETAIL)


def test_an_unreadable_light_gives_a_short_error_and_logs_the_details(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    # Skips __init__, which connects to a real bridge
    client = PhilipsHueClient.__new__(PhilipsHueClient)
    monkeypatch.setattr(client, "_get_lights_by_name", _raise_unreachable_bridge)

    with pytest.raises(LightReadError) as exc_info:
        client._read_light_state("Lamp")

    assert LONG_DETAIL not in str(exc_info.value)
    assert LONG_DETAIL in caplog.text
