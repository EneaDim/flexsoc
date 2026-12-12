"""Reproduce immutable cross-language vectors using the independent Python reference."""
import csv
from pathlib import Path
from demo_model import FixedAdaptiveEqualizer

SCENARIO = "cross_language"


def verify():
    """Check every output and tap update, not just the final coefficient vector."""
    model = FixedAdaptiveEqualizer()
    vectors = Path(__file__).parents[2] / "known_vectors.csv"
    with vectors.open() as stream:
        data = list(csv.reader(stream))
    assert len(data) == 1024

    # Each authored row contains one input code, expected output and eight
    # expected coefficients. Model state must carry across all rows in order.
    for row in data:
        sample, expected_output, *expected_taps = map(int, row)
        assert model.compute(sample) == expected_output
        assert model.taps == expected_taps
