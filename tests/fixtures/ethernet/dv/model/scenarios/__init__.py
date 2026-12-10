"""Independently authored Ethernet model packet scenarios."""
from .common import PacketScenario, frame_body
from . import gmii_min_1000
from . import gmii_pad_1000
from . import mii_100
from . import mii_10
from . import gmii_bad_fcs
from . import mii_phy_error
from . import gmii_no_pad
from . import gmii_long
from . import gmii_ifg_20

GMII_MIN_1000 = gmii_min_1000.SCENARIO
GMII_PAD_1000 = gmii_pad_1000.SCENARIO
MII_100 = mii_100.SCENARIO
MII_10 = mii_10.SCENARIO
GMII_BAD_FCS = gmii_bad_fcs.SCENARIO
MII_PHY_ERROR = mii_phy_error.SCENARIO
GMII_NO_PAD = gmii_no_pad.SCENARIO
GMII_LONG = gmii_long.SCENARIO
GMII_IFG_20 = gmii_ifg_20.SCENARIO

PACKET_SCENARIOS = (GMII_MIN_1000, GMII_PAD_1000, MII_100, MII_10, GMII_BAD_FCS, MII_PHY_ERROR, GMII_NO_PAD, GMII_LONG, GMII_IFG_20,)
SCENARIOS = PACKET_SCENARIOS

def scenario(name: str) -> PacketScenario:
    try:
        return next(case for case in SCENARIOS if case.name == name)
    except StopIteration as exc:
        raise ValueError(f"unknown Ethernet Model scenario: {name}") from exc
