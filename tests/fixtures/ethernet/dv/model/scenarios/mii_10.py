"""Authored Ethernet model scenario mii_10."""
from .common import PacketScenario, frame_body
SCENARIO = PacketScenario("mii_10", ("REQ-TX-01", "REQ-PHY-01"), 10, frame_body(100))
