"""Authored Ethernet model scenario gmii_pad_1000."""
from .common import PacketScenario, frame_body
SCENARIO = PacketScenario("gmii_pad_1000", ("REQ-TX-02", "REQ-RX-01"), 1000, frame_body(42))
