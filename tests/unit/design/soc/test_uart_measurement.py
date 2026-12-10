"""Check serial sampling and profiling acceptance logic without claiming RTL execution."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import asyncio
from collections import deque
from runpy import run_path

import pytest

ROOT = TEST_REPOSITORY
PEER = ROOT / "tests/fixtures/soc/uart_tlul/dv/rtl/functional/scenarios/host_system.py"


@pytest.mark.parametrize("expected", (None, 0x1234ABCD))
def test_read_known_and_measured_words(expected):
    """Use deterministic pin samples to exercise the actual peer's byte order and framing."""
    peer = run_path(str(PEER))
    word = 0x1234ABCD
    response = [0x5A, 1, 0, 0, *word.to_bytes(4, "big")]
    bits = deque(bit for byte in response for bit in peer["frame"](byte))
    drives, checks = [], []

    class Pins:
        """Minimal scenario context for testing the Python peer, not the UART RTL."""

        async def drive(self, clock, **pins):
            drives.append(pins["uart_rx_i"])

        async def wait_cycles(self, clock, cycles):
            assert cycles > 0

        async def wait_event(self, clock, signal, value, **kwargs):
            assert bits[0] == value == 0

        async def check_signals(self, clock, **pins):
            assert bits.popleft() == pins["uart_tx_o"]
            checks.append(pins["uart_tx_o"])

        async def sample(self, clock, *pins):
            return {pins[0]: bits.popleft()}

        async def parallel(self, *coroutines):
            await asyncio.gather(*coroutines)

    actual = asyncio.run(peer["read"](Pins(), 0x20001234, expected, bit_cycles=128))
    assert actual == word and not bits
    assert len(checks) == (48 if expected is None else 80)
    request = [0xA5, 0, 15, *bytes.fromhex("34120020")]
    assert drives == [bit for byte in request for bit in (*peer["frame"](byte), 1)]
