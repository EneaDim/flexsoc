"""Authored Ethernet model scenario gmii_min_1000."""
from .common import PacketScenario, frame_body
SCENARIO = PacketScenario("gmii_min_1000", ("REQ-TX-01", "REQ-RX-01"), 1000, frame_body(60))
