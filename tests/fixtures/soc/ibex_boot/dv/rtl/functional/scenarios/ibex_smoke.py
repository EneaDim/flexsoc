"""Fast pin-level boot diagnostic; the full regression remains ibex_boot."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, Testbench
from .ibex_boot import RAM, boot, read


# Live DUT sequence: bind the actual hardware and execute the authored checks.
async def sequence(tb: Testbench) -> None:
    """Observe boot, IRQ, GPIO and the independent CPU-produced RAM signature."""
    await boot(tb)
    await read(tb, RAM + 8, 0x600D600D)


# Scenario contract: construct the plan without starting a simulator.
def build(seed=1):
    """Use exactly the same DUT, firmware and physical UART as the full test."""
    return Scenario("ibex_smoke", sequence, timeout_us=5000, seed=seed)
