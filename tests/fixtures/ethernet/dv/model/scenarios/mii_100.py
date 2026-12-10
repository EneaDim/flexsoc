"""Authored Ethernet model scenario mii_100."""
from .common import PacketScenario, frame_body
SCENARIO = PacketScenario("mii_100", ("REQ-TX-01", "REQ-PHY-01"), 100, frame_body(100))
