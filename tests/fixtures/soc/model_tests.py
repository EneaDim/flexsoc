"""Run the authored SoC functional scenario with independent expected values."""
import pytest
from demo_soc_model import ReferenceModel
from scenarios.functional import verify


@pytest.mark.parametrize("case", ["functional"])
def test_model_case(case):
    """Check the functional system without simulating the RTL fabric."""
    verify(ReferenceModel())
