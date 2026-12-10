"""Fast pin-level boot diagnostic; the full regression remains ibex_boot."""
from flexsoc.tasks.dv.rtl.functional.tests import Scenario
from .ibex_boot import RAM, boot, read


async def sequence(ctx):
    """Observe boot, IRQ, GPIO and the independent CPU-produced RAM signature."""
    await boot(ctx)
    await read(ctx, RAM + 8, 0x600D600D)


def build(seed=1):
    """Use exactly the same DUT, firmware and physical UART as the full test."""
    return Scenario("ibex_smoke", sequence, timeout_us=5000, seed=seed)
