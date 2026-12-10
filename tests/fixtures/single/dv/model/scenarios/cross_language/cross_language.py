"""Reproduce immutable cross-language vectors using the independent Python reference."""
import csv
from pathlib import Path
from demo_model import FixedAdaptiveEqualizer

SCENARIO = "cross_language"


def verify():
    """Check every output and tap update, not just the final coefficient vector."""
    m=FixedAdaptiveEqualizer()
    with (Path(__file__).parents[2]/"known_vectors.csv").open() as f:
        data=list(csv.reader(f))
    assert len(data)==1024
    for row in data:
        x,y,*taps=map(int,row)
        assert m.compute(x)==y and m.taps==taps
