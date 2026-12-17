"""Verify reset ownership and independent monitor suppression without a simulator."""
import asyncio
from types import SimpleNamespace

import pytest

from flexsoc.templates.dv.rtl.functional.support import Scenario, Testbench as RuntimeTestbench


def make_tb():
    """Construct two clock domains for component-level policy checks."""
    async def sequence(tb):
        """No simulation is performed by these component checks."""
    dut = SimpleNamespace(clk_a=object(), clk_b=object(), rst_n=object())
    tb = RuntimeTestbench(dut, Scenario("probe", sequence), inputs=(), outputs=())
    tb.add_clock("clk_a", 10000, True)
    tb.add_clock("clk_b", 14000, True)
    tb.phase = "FUNCTIONAL"
    return tb


def test_reset_scope_and_shared_polarity():
    """Do not suppress unrelated domains or accept inconsistent physical reset polarity."""
    tb = make_tb()
    tb.add_reset("a", "clk_a", "rst_n", True)
    with pytest.raises(ValueError, match="conflicting reset polarity"):
        tb.add_reset("b", "clk_b", "rst_n", False)
    tb.reset_active = True
    tb.reset_clocks = {"clk_a"}
    assert tb.monitor_in_reset("clk_a") and not tb.monitor_in_reset("clk_b")
    tb.reset_active = False
    tb.reset_clocks.clear()
    assert not tb.monitor_in_reset("clk_a")
    tb.phase = "RESET"
    assert all(tb.monitor_in_reset(clock) for clock in tb.clocks)


@pytest.mark.parametrize("owner", ("drivers", "sources", "sinks", "active_drives", "requested"))
def test_reset_rejects_nonquiescent_operations(owner):
    """Reject active transfer owners and outstanding requests before touching DUT pins."""
    tb = make_tb()
    if owner == "active_drives":
        tb.active_drives.add("pin")
    elif owner == "requested":
        tb.requested["input"] = [{"data": 1}]
    else:
        getattr(tb, owner)["busy"] = SimpleNamespace(busy=True)
    with pytest.raises(RuntimeError, match="active transaction"):
        asyncio.run(tb.reset())
    assert tb.phase == "FUNCTIONAL" and not tb.reset_active


def test_active_reset_rejects_new_operations():
    """Prevent a parallel authored task from entering a managed transfer during reset."""
    tb = make_tb()
    tb.reset_active = True
    for operation in (tb.reset(), tb.send("input"), tb.csr("CTRL"),
                      tb.drive("clk_a", data=1), tb.set_backpressure("output", True)):
        with pytest.raises(RuntimeError, match="active reset"):
            asyncio.run(operation)
    with pytest.raises(RuntimeError, match="active reset"):
        tb.expect("output", ({"data": 1},))


def test_invalid_reset_does_not_change_phase():
    """Validate reset arguments before mutating runtime state or importing Cocotb."""
    tb = make_tb()
    with pytest.raises(ValueError, match="unknown reset"):
        asyncio.run(tb.reset("missing"))
    with pytest.raises(ValueError, match="positive cycles"):
        asyncio.run(tb.reset(cycles=0))
    assert tb.phase == "FUNCTIONAL" and not tb.reset_active


def test_reset_preserves_pending_expectations():
    """Never flush an outstanding output expectation to make a reset pass."""
    from flexsoc.templates.dv.rtl.functional.support import StreamExpectation

    tb = make_tb()
    tb.scoreboard.expect("output", StreamExpectation(({"data": 3},)))
    with pytest.raises(AssertionError, match="missing output transfers"):
        asyncio.run(tb.reset())
    assert tb.scoreboard.metrics()["pending_transactions"] == 1
    assert tb.phase == "FUNCTIONAL" and not tb.reset_active
