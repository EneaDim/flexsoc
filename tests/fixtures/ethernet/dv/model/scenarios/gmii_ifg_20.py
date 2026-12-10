"""Authored Ethernet model scenario gmii_ifg_20."""
from .common import PacketScenario, frame_body
SCENARIO = PacketScenario("gmii_ifg_20", ("REQ-TX-03",), 1000, frame_body(100), ifg=20)
