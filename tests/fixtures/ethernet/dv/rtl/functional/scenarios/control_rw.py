"""Verify each requested TX/RX enable and its effective acknowledged state."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench


def build(seed: int = 1) -> Scenario:
    # 1. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        CSR = tb.regmap.PRIMARY
        await tb.drive("clk_i", phy_speed_i=2, phy_speed_valid_i=1)
        # Exercise each enable independently and require mailbox completion.
        for tx, rx in ((1, 0), (0, 1), (1, 1), (0, 0)):
            control = CSR.CTRL(TX_ENABLE=tx, RX_ENABLE=rx)
            status = CSR.STATUS(SPEED=2, SPEED_VALID=1, TX_ENABLED=tx,
                                RX_ENABLED=rx, CFG_PENDING=0)
            await tb.write(CSR.CTRL.path, control)
            await tb.check(CSR.CTRL.path, control)
            await tb.poll(CSR.STATUS.path, status, mask=CSR.STATUS.mask, timeout_cycles=1000)

    # 2. Scenario contract: declare configuration and checks for the runner.
    return Scenario("control_rw", sequence, expected={"wire_tx": (), "packet_rx": ()}, seed=seed)
