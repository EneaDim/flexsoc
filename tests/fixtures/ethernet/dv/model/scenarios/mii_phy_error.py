"""Authored Ethernet model scenario mii_phy_error."""
from .common import PacketScenario, frame_body
SCENARIO = PacketScenario("mii_phy_error", ("REQ-RX-03",), 100, frame_body(60), phy_error=True)
