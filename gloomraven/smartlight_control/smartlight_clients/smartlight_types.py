from enum import StrEnum

from gloomraven.smartlight_control.smartlight_clients.philips_hue_client import (
    PhilipsHueClient,
)
from gloomraven.smartlight_control.smartlight_clients.philips_wiz_client import (
    PhilipsWizClient,
)
from gloomraven.smartlight_control.smartlight_clients.smartlight_client import SmartlightClient


class SupportedBrands(StrEnum):
    HUE = "hue"
    WIZ = "wiz"


def create_smartlight_client(smartlight_brand: SupportedBrands, bridge_ip: str | None) -> SmartlightClient:
    """:param bridge_ip: Needed for Hue, unused for WiZ, which finds its lights itself."""
    if smartlight_brand == SupportedBrands.HUE:
        if bridge_ip is None:
            raise ValueError("A Hue client needs the IP address of the bridge")
        return PhilipsHueClient(bridge_ip)
    if smartlight_brand == SupportedBrands.WIZ:
        return PhilipsWizClient()
    raise ValueError(f"Smartlight client not implemented for brand {smartlight_brand}")
