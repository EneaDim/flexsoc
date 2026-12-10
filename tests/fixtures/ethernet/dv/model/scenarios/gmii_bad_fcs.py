"""Authored Ethernet model scenario gmii_bad_fcs."""
from .common import PacketScenario, frame_body
SCENARIO = PacketScenario("gmii_bad_fcs", ("REQ-RX-02",), 1000, frame_body(74), bad_fcs=True)
