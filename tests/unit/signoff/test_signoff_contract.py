"""Check analysis ordering, native script contracts and explicit selection."""
from pathlib import Path

import pytest

from flexsoc.tasks.signoff.common import ANALYSES
from flexsoc.tasks.signoff.eqy.eqy import EqyRequest, EqyTask
from flexsoc.tasks.signoff.sta.sta import StaRequest, StaTask
from flexsoc.templates.engine import templates
from tests.support.cli import CLIClient


@pytest.mark.parametrize("stage,multiclock", (("post_syn", False), ("post_impl", True)))
def test_eqy_template(stage, multiclock):
    """Use exactly one bounded SBY strategy and both explicit design inputs."""
    text = templates.render("signoff/eqy/eqy.eqy.j2", stage=stage,
        rtl_listing=Path("/run/rtl.f"), gold=Path("/run/gold.v"), gate=Path("/run/gate.v"),
        top="demo", parameters={"N": 8}, cell_models=(), liberty=Path("/pdk/cells.lib"),
        multiclock=multiclock, depth=5, partition_timeout=30)
    assert text.count("[strategy ") == 1
    assert "use sat" not in text and "use sby\nengine smtbmc bitwuzla\ndepth 5\ntimeout 30" in text
    assert "read_verilog -formal /run/gate.v" in text
    assert ("option multiclock on" in text) == multiclock
    if stage == "post_syn":
        assert "read_slang -D SYNTHESIS --ignore-assertions -G N=8 -f /run/rtl.f --top demo" in text
    else:
        assert "read_verilog -formal /run/gold.v" in text
    assert "plugin -i" not in text and "-m slang" not in text


def test_analysis_names_and_default_depth(tmp_path):
    """Use independent authored settings and reject aggregate execution."""
    run = tmp_path / "run"
    client = CLIClient()
    client.execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    task = EqyTask(EqyRequest("show", run))
    assert task.defaults()["proof_depth"] == 5
    assert ANALYSES == ("sta", "power_estimate", "gls", "power_analysis", "fusion", "eqy")
    scope = ("--stage", "post_syn", "--ws", run, "--isolated", "--json")
    for name in ANALYSES:
        created = client.execute(name, *scope, "--setup").require().json()
        assert created["status"] == "CREATED"
        assert f"/{name}/" in created["settings"]
        client.execute(name, *scope, "--validate").require()
    snapshot = {p.relative_to(run): p.read_bytes() for p in run.rglob("*") if p.is_file()
                and "logs" not in p.parts}
    for name in ANALYSES:
        assert client.execute(name, *scope, "--show").require().json()["status"] == "NOT_RUN"
    result = client.execute("signoff", *scope, "--show").require().json()
    assert set(result["details"]) == set(ANALYSES)
    assert result["status"] == "NOT_RUN"
    for action in ("--setup", "--validate", "--run"):
        client.execute("signoff", *scope, action).require(2)
    assert {p.relative_to(run): p.read_bytes() for p in run.rglob("*") if p.is_file()
            and "logs" not in p.parts} == snapshot


def test_workloads_are_explicit_and_independent(tmp_path):
    """An optional workload never becomes the default or overwrites smoke settings."""
    run = tmp_path / "run"
    client = CLIClient()
    client.execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    scope = ("gls", "--stage", "post_syn", "--ws", run, "--json")
    extra = client.execute(*scope, "--setup", "--test", "latency").require().json()
    smoke = client.execute(*scope, "--setup").require().json()
    assert extra["settings"].endswith("/gls/latency/settings.json")
    assert smoke["settings"].endswith("/gls/smoke/settings.json")
    assert Path(extra["settings"]).is_file() and Path(smoke["settings"]).is_file()
    client.execute(*scope, "--summary", "--new-attempt").require(2)
    client.execute(*scope, "--run", "--new-attempt", "--reuse").require(2)


def test_presynth_rendering():
    """Render native paths and specialization directly, without text replacement."""
    script = templates.render("syn/yosys/presynth_slang.ys.j2", liberty="/pdk/cells.lib",
        ips="/repository/hw/ips", clock_gate_map="", filelists=("/run/rtl.f",),
        top="demo", output="/run/pre.json", parameters={"N": 8})
    assert "-I /repository/hw/ips/prim" in script and "-G N=8" in script
    assert "../hw" not in script and "--top demo" in script


def test_explicit_native_limits(tmp_path):
    """Use bounded proof defaults and reject invalid limits before running a tool."""
    import json
    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    task = EqyTask(EqyRequest("setup", run))
    task.setup()
    before = task.settings.read_bytes()
    assert task.configuration()["proof_timeout"] == 300
    assert task.configuration()["partition_timeout"] == 30
    assert task.settings.read_bytes() == before
    data = json.loads(before)
    task.settings.write_text(json.dumps({**data, "proof_timeout": 900, "partition_timeout": 60}))
    assert task.configuration()["proof_timeout"] == 900
    task.settings.write_text(json.dumps({**data, "proof_timeout": 0}))
    with pytest.raises(ValueError, match="proof_timeout"):
        task.configuration()
    sta = StaTask(StaRequest("setup", run))
    sta.setup()
    assert sta.configuration()["sdf"] is False
    sta.settings.write_text(json.dumps({"sdf": True}))
    assert sta.configuration()["sdf"] is True
    assert sta.configuration()["path_limit"] == 10
    sta.settings.write_text(json.dumps({"sdf": False, "path_limit": 0}))
    with pytest.raises(ValueError, match="path_limit"):
        sta.configuration()
    sta.settings.write_text(json.dumps({"sdf": False, "path_limit": 20}))
    assert sta.configuration()["path_limit"] == 20
