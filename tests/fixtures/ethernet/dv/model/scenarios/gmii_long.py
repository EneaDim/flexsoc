"""Authored Ethernet model scenario gmii_long."""
from .common import PacketScenario, frame_body
SCENARIO = PacketScenario("gmii_long", ("REQ-TX-01", "REQ-RX-01"), 1000, frame_body(1514))
