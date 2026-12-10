"""Authored Ethernet model scenario gmii_no_pad."""
from .common import PacketScenario, frame_body
SCENARIO = PacketScenario("gmii_no_pad", ("REQ-TX-02",), 1000, frame_body(59), padding=False)
