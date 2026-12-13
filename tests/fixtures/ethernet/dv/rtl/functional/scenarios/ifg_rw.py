"""Verify IFG readback and completion of the configuration mailbox."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench


def build(seed: int = 1) -> Scenario:
    # 1. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        CSR = tb.regmap.PRIMARY
        for gap in (16, 12):
            await tb.write(CSR.IFG.path, CSR.IFG(VALUE=gap))
            await tb.check(CSR.IFG.path, gap)
            # STATUS.CFG_PENDING must clear before relying on the new value.
            # gmii_ifg_20 separately checks the actual on-wire minimum gap.
            await tb.poll(CSR.STATUS.path, 0, mask=CSR.STATUS.field("CFG_PENDING").mask, timeout_cycles=1000)

    # 2. Scenario contract: declare configuration and checks for the runner.
    return Scenario("ifg_rw", sequence, expected={"wire_tx": (), "packet_rx": ()}, seed=seed)
