"""Reproduce immutable cross-language vectors for the streaming complex model."""
import csv
from pathlib import Path
from demo_model import FixedTiming

SCENARIO = "cross_language"


def verify():
    """Check valid positions, I/Q values and every PI/TED state."""
    model = FixedTiming()
    path = Path(__file__).parents[2] / "known_vectors.csv"
    with path.open() as stream:
        rows = list(csv.reader(stream))
    assert len(rows) == 1024

    # The immutable CSV includes cycles with no output. Check output validity
    # separately from I/Q data and the loop state on every accepted sample.
    for row in rows:
        i, q, valid, expected_i, expected_q, integral, error = map(int, row)
        observed = model.compute((i, q))
        assert bool(observed) == bool(valid)
        if valid:
            assert observed == ((expected_i, expected_q),)
        assert model.integral == integral
        assert model.error == error
