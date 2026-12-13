"""Authored boundary for focused structural tests; no producer runs implicitly."""
import json
from pathlib import Path
import shutil

import pytest
from tests.support.cli import CLIClient


def require_slang() -> None:
    """Skip explicitly when the required native compiler is unavailable."""
    if shutil.which("slang") is None:
        pytest.skip("native Slang executable unavailable")


def author_clocked_top(cli: CLIClient, run: Path) -> None:
    """Author a small actual DUT with arbitrary clock/reset names and explicit intent."""
    cli.execute("config", "--init", "--name", "probe", "--ws", run, "--isolated").require()
    settings = run / ".fx/settings.json"
    config = json.loads(settings.read_text())
    config.update(csr_banks={}, clock_domains=[{"name": "transport", "clock": "oscillator",
        "reset": "clear", "reset_polarity": "active_low", "period_ns": 10.0}])
    settings.write_text(json.dumps(config))
    cli.execute("config", "--validate", "--ws", run, "--isolated").require()
    top = run / "design/rtl/interfaces/reg_iface/probe.sv"
    top.parent.mkdir(parents=True)
    top.write_text("""module probe(input logic oscillator, input logic clear,
                 input logic data_i, output logic data_o);
    always_ff @(posedge oscillator or negedge clear)
        if (!clear) data_o <= 1'b0; else data_o <= data_i;
endmodule
""")


def author_ethernet_replay(run: Path) -> Path:
    """Prepare authored Ethernet cases using the real Python Model producer."""
    from scripts.run_ip_flow import seed_fixture
    from flexsoc.tasks.dv.model.tests import ModelTestsRequest, ModelTestsTask

    seed_fixture(run, "ethernet", "spec", "design/model", "dv/model", "dv/rtl/functional")
    result = ModelTestsTask(ModelTestsRequest("run", run)).run()
    assert result.status == "PASS", result
    return run / "dv/rtl/functional/scenarios"
