"""Replay the checked short GMII packet from the independent Model Test."""
from pathlib import Path

from flexsoc.tasks.dv.rtl.functional.tests import Register, Scenario, StreamExpectation, Testbench
from flexsoc.tasks.dv.vectors import load_verified_vectors, wire_records
from .common import link_clocks


def build(seed: int = 1) -> Scenario:
    """Map verified functional intent to the GMII hardware configuration."""
    # 1. Load the verified Model workload and check the hardware data format.
    run = Path(__file__).resolve().parents[4]
    vector = load_verified_vectors(run, "gmii_pad_1000", seed)
    data = vector.data
    config = data["configuration"]
    speed, padding, ifg = config["speed"], config["padding"], config["ifg"]
    if (speed != 1000 or padding is not True or config["length"] != 42
            or config["bad_fcs"] or config["phy_error"] or not 12 <= ifg <= 255):
        raise ValueError("GMII padding replay requires a valid short padded packet")
    packet_fields = {"data": {"width": 8, "signed": False},
                     "last": {"width": 1, "signed": False},
                     "error": {"width": 1, "signed": False}}
    wire_fields = {"data": {"width": 8, "signed": False}, "error": {"width": 1, "signed": False}}
    for direction, name, fields in (("inputs", "packet_tx", packet_fields),
                                    ("inputs", "wire_rx", wire_fields),
                                    ("expected", "wire_tx", wire_fields),
                                    ("expected", "packet_rx", packet_fields)):
        if data[direction][name]["fields"] != fields:
            raise ValueError(f"GMII replay field format disagrees: {name}")
    # Convert the sealed transactions to wire bit patterns; do not recalculate the oracle.
    tx = wire_records(data["inputs"]["packet_tx"])
    rx_wire = wire_records(data["inputs"]["wire_rx"])
    tx_wire = wire_records(data["expected"]["wire_tx"])
    rx = wire_records(data["expected"]["packet_rx"])
    wire_frames = (StreamExpectation(tx_wire, contiguous=True),)

    # 2. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        CSR = tb.regmap.PRIMARY
        # Observe effective configuration before sending any packet.
        await tb.drive("clk_i", phy_speed_i=2, phy_speed_valid_i=1)
        await tb.wait_cycles("tx_clk_o", 20)
        await tb.wait_cycles("rx_clk_o", 20)
        status = CSR.STATUS(SPEED=2, SPEED_VALID=1, TX_ENABLED=1,
                            RX_ENABLED=1, CFG_PENDING=0)
        await tb.poll(CSR.STATUS.path, status, mask=CSR.STATUS.mask, timeout_cycles=1000)
        # TX: drive packet data and wait for the independently predicted wire frame.
        await tb.send("packet_tx", tx)
        await tb.wait_checked("wire_tx")
        # RX: supply the wire frame and check the decoded packet.
        await tb.send("wire_rx", rx_wire)
        await tb.wait_checked("packet_rx")
        # Allow event counters to cross domains before checking CSR readback.
        await tb.wait_cycles("rx_clk_o", 12)
        await tb.wait_cycles("clk_i", 12)
        await tb.check(CSR.TX_UNDERFLOW_COUNT.path, 0)
        await tb.check(CSR.RX_BAD_FRAME_COUNT.path, 0)
        await tb.check(CSR.RX_BAD_FCS_COUNT.path, 0)

    # 3. Scenario contract: declare configuration and checks for the runner.
    # Ordered CONFIG accesses use raw contract values: CTRL enables TX/RX.
    # The runtime resolves the names through the generated CSR map.
    return Scenario(
        "gmii_pad_1000", sequence,
        rtl_parameters={"PHY_MII_MODE": 0, "TX_ENABLE_PADDING": int(padding)},
        model_config=config, model_vector=vector,
        csr_config=(Register("write", "CTRL", 0b11), Register("expect", "CTRL", 0b11),
                    Register("write", "IFG", ifg), Register("expect", "IFG", ifg)),
        inputs={"packet_tx": tx * len(wire_frames), "wire_rx": rx_wire},
        expected={"wire_tx": wire_frames, "packet_rx": (StreamExpectation(rx),)},
        clock_periods=link_clocks(speed), seed=seed, timeout_us=1000,
    )
