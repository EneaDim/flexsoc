"""Check shared public analysis interfaces without fabricating tool results."""
import json

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


@pytest.mark.parametrize("scope", ("cdc", "rdc"))
def test_crossing_docs_accept_axi_full(scope, capsys):
    """AXI Full is a valid structural interface, not a new qualification scope."""
    assert FlexSoCCLI()([scope, "--docs", "--itf", "axi", "--json", "--isolated"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["interface"] == "axi"
    assert len(data["details"]["rules"]) == (17 if scope == "cdc" else 18)
