"""Check analysis ordering, native script contracts and explicit selection."""
from pathlib import Path

import pytest

from flexsoc.tasks.signoff.signoff import ANALYSES, SignoffTask
from flexsoc.tasks.syn.common import ASICRequest
from flexsoc.templates.engine import templates
from tests.support.cli import CLIClient


@pytest.mark.parametrize("stage,multiclock", (("post_syn", False), ("post_impl", True)))
def test_eqy_template(stage, multiclock):
    """Use exactly one bounded SBY strategy and both explicit design inputs."""
    text = templates.render("signoff/eqy/eqy.eqy.j2", stage=stage,
        rtl_listing=Path("/run/rtl.f"), gold=Path("/run/gold.v"), gate=Path("/run/gate.v"),
        top="demo", parameters={"N": 8}, cell_models=(), liberty=Path("/pdk/cells.lib"),
        multiclock=multiclock, depth=5)
    assert text.count("[strategy ") == 1
    assert "use sat" not in text and "use sby\nengine smtbmc bitwuzla\ndepth 5\ntimeout 300" in text
    assert "read_verilog -formal /run/gate.v" in text
    assert ("option multiclock on" in text) == multiclock
    if stage == "post_syn":
        assert "read_slang -D SYNTHESIS --ignore-assertions -G N=8 -f /run/rtl.f --top demo" in text
    else:
        assert "read_verilog -formal /run/gold.v" in text
    assert "plugin -i" not in text and "-m slang" not in text


def test_analysis_names_and_default_depth(tmp_path):
    """Expose a single spelling for every independently selectable analysis."""
    run = tmp_path / "run"
    client = CLIClient()
    client.execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    task = SignoffTask(ASICRequest("show", run))
    assert task.defaults()["proof_depth"] == 5
    assert ANALYSES == ("sta", "power_estimate", "gls", "power_analysis", "fusion", "eqy")
    scope = ("signoff", "--stage", "post_syn", "--ws", run, "--isolated", "--json")
    client.execute(*scope, "--setup").require()
    client.execute(*scope, "--validate").require()
    snapshot = {p.relative_to(run): p.read_bytes() for p in run.rglob("*") if p.is_file()
                and "logs" not in p.parts}
    for name in ANALYSES:
        result = client.execute(*scope, "--show", "--analysis", name).require().json()
        assert list(result["details"]) == [name] and result["status"] == "NOT_RUN"
    for name in ("equiv", "power_activity"):
        client.execute(*scope, "--show", "--analysis", name).require(2)
    assert {p.relative_to(run): p.read_bytes() for p in run.rglob("*") if p.is_file()
            and "logs" not in p.parts} == snapshot


def test_presynth_rendering():
    """Render native paths and specialization directly, without text replacement."""
    script = templates.render("syn/yosys/presynth_slang.ys.j2", liberty="/pdk/cells.lib",
        ips="/repository/hw/ips", clock_gate_map="", filelists=("/run/rtl.f",),
        top="demo", output="/run/pre.json", parameters={"N": 8})
    assert "-I /repository/hw/ips/prim" in script and "-G N=8" in script
    assert "../hw" not in script and "--top demo" in script
