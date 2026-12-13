"""Verify interrupt masking, test events and write-one-to-clear semantics."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench


def build(seed: int = 1) -> Scenario:
    # 1. Live DUT sequence: executed by the runner, never by build/validate.
    async def sequence(tb: Testbench) -> None:
        CSR = tb.regmap.PRIMARY
        await tb.write(CSR.INTR_ENABLE.path, CSR.INTR_ENABLE(TX_UNDERFLOW=1, RX_BAD_FRAME=1, RX_BAD_FCS=1))
        await tb.check(CSR.INTR_ENABLE.path, CSR.INTR_ENABLE(TX_UNDERFLOW=1, RX_BAD_FRAME=1, RX_BAD_FCS=1))
        await tb.write(CSR.INTR_TEST.path, CSR.INTR_TEST(TX_UNDERFLOW=1, RX_BAD_FRAME=1, RX_BAD_FCS=1))
        await tb.check(CSR.INTR_STATE.path, CSR.INTR_STATE(TX_UNDERFLOW=1, RX_BAD_FRAME=1, RX_BAD_FCS=1))
        await tb.check_signals("clk_i", intr_tx_underflow_o=1, intr_rx_bad_frame_o=1, intr_rx_bad_fcs_o=1)
        await tb.write(CSR.INTR_ENABLE.path, 0)
        await tb.check_signals("clk_i", intr_tx_underflow_o=0, intr_rx_bad_frame_o=0, intr_rx_bad_fcs_o=0)
        await tb.check(CSR.INTR_ENABLE.path, 0)
        await tb.write(CSR.INTR_STATE.path, CSR.INTR_STATE(TX_UNDERFLOW=1, RX_BAD_FRAME=1, RX_BAD_FCS=1))
        await tb.check(CSR.INTR_STATE.path, 0)

    # 2. Scenario contract: declare configuration and checks for the runner.
    return Scenario("irq_enable_rw", sequence, expected={"wire_tx": (), "packet_rx": ()}, seed=seed)
