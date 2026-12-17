"""Ordered transaction comparison with exact and numerical output checks."""
from __future__ import annotations

from fractions import Fraction

from .scenario import StreamExpectation
from .export import finite_number, validate_numeric_format


class Scoreboard:
    """Count actual comparisons and fail at the first mismatching observation."""

    def __init__(self):
        """Initialize counters for one simulation attempt."""
        self.executed = self.failed = self.passed = self.unexpected = 0
        self.pending = {}
        self.registered = {}
        self.completed = {}

    def expect(self, interface: str, frame: StreamExpectation):
        """Register a FIFO frame and return its cumulative completion ticket."""
        from collections import deque
        queue = self.pending.setdefault(interface, deque())
        # Freeze the authored policy once per frame, just like expected data.
        numeric = {name: dict(fmt) for name, fmt in frame.numeric.items()}
        for index, record in enumerate(frame.records):
            queue.append((dict(record), frame.min_idle_cycles if index == 0 else 0,
                          frame.contiguous and index > 0, numeric))
        self.registered[interface] = self.registered.get(interface, 0) + len(frame.records)
        return interface, self.registered[interface]

    def observe(self, interface: str, payload: dict[str, int], idle_cycles: int):
        """Consume exactly one observed transfer, including unexpected/duplicate detection."""
        queue = self.pending.get(interface)
        if not queue:
            self.failed += 1
            self.unexpected += 1
            raise AssertionError(f"{interface}: unexpected output {payload}")
        expected, gap, contiguous, numeric = queue.popleft()
        if idle_cycles < gap or (contiguous and idle_cycles):
            self.failed += 1
            raise AssertionError(f"{interface}: invalid frame gap {idle_cycles}")
        if set(payload) != set(expected):
            self.failed += 1
            raise AssertionError(f"{interface}: payload fields differ")
        for name, value in expected.items():
            if name in numeric:
                self.compare_numeric(f"{interface}.{name}", payload[name], value, numeric[name])
            else:
                self.compare(f"{interface}.{name}", payload[name], value)
        self.completed[interface] = self.completed.get(interface, 0) + 1

    def finish(self):
        """Reject every remaining expected transfer; never clear pending silently."""
        missing = {name: len(queue) for name, queue in self.pending.items() if queue}
        if missing:
            self.failed += 1
            raise AssertionError(f"missing output transfers: {missing}")

    def compare(self, name: str, actual: int, expected: int, *, mask: int | None = None):
        """Compare values using an optional register bit mask, never a bus strobe."""
        self.executed += 1
        got, want = (actual, expected) if mask is None else (actual & mask, expected & mask)
        if got != want:
            self.failed += 1
            raise AssertionError(f"{name}: got={got:#x}, expected={want:#x}, mask={mask!r}")
        self.passed += 1

    def compare_numeric(self, name: str, actual: int, expected: int | float, fmt: dict):
        """Decode fixed-point bits and apply the reference-relative error bound."""
        validate_numeric_format(fmt)
        if not finite_number(expected):
            raise ValueError(f"{name}: invalid numerical reference")
        self.executed += 1
        width = fmt["width"]
        if type(actual) is not int or not 0 <= actual < (1 << width):
            self.failed += 1
            raise AssertionError(f"{name}: invalid {width}-bit observed code {actual!r}")
        code = actual - (1 << width) if fmt["signed"] and actual & (1 << (width - 1)) else actual
        # Exact rational arithmetic avoids a second rounding at the tolerance
        # boundary; the authored reference may itself be floating point.
        observed = Fraction(code, 1 << fmt["fractional_bits"])
        reference = Fraction(expected)
        error = abs(observed - reference)
        limit = Fraction(fmt["atol"]) + Fraction(fmt["rtol"]) * abs(reference)
        if error > limit:
            self.failed += 1
            raise AssertionError(f"{name}: decoded={observed}, reference={reference}, error={error}, limit={limit}")
        self.passed += 1

    def metrics(self) -> dict:
        """Expose actual checks and remaining FIFO expectations at completion."""
        return {"passed_checks": self.passed, "failed_checks": self.failed,
                "unexpected_transactions": self.unexpected,
                "pending_transactions": sum(len(queue) for queue in self.pending.values()),
                "completed_transactions": dict(self.completed)}
