"""Check the guard/sticky rounding identity independently of an RTL simulator."""
from pathlib import Path
import random
import runpy

ROOT = Path(__file__).resolve().parents[2] / "fixtures/single"
REFERENCE = runpy.run_path(str(ROOT / "design/model/dsp_model/arithmetic/fixed.py"))["round_shift"]


def guard_sticky(value: int, shift: int) -> int:
    """Model the proposed RTL's 64-bit unsigned discarded-fraction alignment."""
    if not shift:
        return value
    discarded = (value << (64 - shift)) & ((1 << 64) - 1)
    quotient = value >> shift
    return quotient + int(bool(discarded >> 63) and
                          (bool(discarded & ((1 << 63) - 1)) or bool(quotient & 1)))


def test_guard_sticky_matches_bit_exact_model():
    """Exercise every shift, signed ties, extremes and deterministic random values."""
    rng = random.Random(138)
    for shift in range(64):
        half = 1 << max(0, shift - 1)
        candidates = set(range(-128, 128)) | {-(1 << 63), (1 << 63) - 1}
        candidates |= {base + delta for base in (-3 * half, -half, half, 3 * half)
                       for delta in (-1, 0, 1) if -(1 << 63) <= base + delta < (1 << 63)}
        candidates |= {rng.randrange(-(1 << 63), 1 << 63) for _ in range(256)}
        for value in candidates:
            assert guard_sticky(value, shift) == REFERENCE(value, shift), (value, shift)
