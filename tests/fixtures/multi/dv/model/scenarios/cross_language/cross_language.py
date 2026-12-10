"""Reproduce immutable cross-language vectors for the streaming complex model."""
import csv
from pathlib import Path
from demo_model import FixedTiming

SCENARIO = "cross_language"


def verify():
    """Check valid positions, I/Q values and every PI/TED state."""
    m=FixedTiming()
    with (Path(__file__).parents[2]/"known_vectors.csv").open() as f:
        data=list(csv.reader(f))
    assert len(data)==1024
    for row in data:
        i,q,valid,yi,yq,integral,error=map(int,row)
        out=m.compute((i,q))
        assert bool(out)==bool(valid)
        if valid: assert out==((yi,yq),)
        assert m.integral==integral and m.error==error
