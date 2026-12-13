"""Verify independent register reset defaults after a real hardware reset."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench


def build(seed: int = 1) -> Scenario:
    # 1. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        CSR = tb.regmap.PRIMARY
        await tb.reset(cycles=8)
        await tb.check(CSR.CTRL.path, 0)
        await tb.check(CSR.IFG.path, 12)
        await tb.check(CSR.INTR_ENABLE.path, 0)
        await tb.check(CSR.INTR_STATE.path, 0)
        for register in ("TX_UNDERFLOW_COUNT", "RX_BAD_FRAME_COUNT", "RX_BAD_FCS_COUNT"):
            await tb.check(CSR.reg(register).path, 0)

    # 2. Scenario contract: declare configuration and checks for the runner.
    return Scenario("reset_defaults", sequence, expected={"wire_tx": (), "packet_rx": ()}, seed=seed)
