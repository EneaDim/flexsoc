"""Exercise the public FSM CLI and real external graph/RTL tools."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


def generate(run, capsys, *, publish=False):
    """Run the actual public command path and return generated artifact paths."""
    cli = FlexSoCCLI()
    args = ["fsm", "--ws", str(run), "--name", "controller", "--isolated", "--json"]
    for action in ("--setup", "--validate"):
        assert cli([*args, action]) == 0
        capsys.readouterr()
    assert cli([*args, "--run", *(["--publish-rtl"] if publish else [])]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "GENERATED"
    assert result["generation"]["freshness"] == "CLEAN"
    return cli, args, result


def test_public_cli(tmp_path, capsys):
    """Verify root catalogue, help, JSON, failures and read-only views."""
    cli = FlexSoCCLI()
    assert cli(["-h"]) == 0
    assert "fsm" in capsys.readouterr().out
    assert cli(["fsm", "-h"]) == 0
    assert "--publish-rtl" in capsys.readouterr().out
    cli, args, result = generate(tmp_path, capsys)
    assert len(result["outputs"]) == 4
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*") if p.is_file()}
    assert cli([*args, "--summary"]) == 0
    assert json.loads(capsys.readouterr().out)["details"]["steps"] == 2
    assert cli([*args, "--show"]) == 0
    assert len(json.loads(capsys.readouterr().out)["details"]["patterns"]) == 2
    assert cli([*args, "--setup", "--run"]) == 2
    assert cli([*args, "--validate", "--publish-rtl"]) == 2
    assert {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*") if p.is_file()} == before


def test_graphviz_output(tmp_path, capsys):
    """Render the actual generated DOT using Graphviz, outside the FSM producer."""
    dot = shutil.which("dot")
    if dot is None:
        pytest.skip("Graphviz dot is unavailable")
    _, _, result = generate(tmp_path, capsys)
    graph = next(p for p in result["outputs"] if p.endswith(".gv"))
    svg = subprocess.run([dot, "-Tsvg", graph], check=True, capture_output=True, text=True).stdout
    assert "<svg" in svg and "IDLE" in svg and "BUSY" in svg


@pytest.mark.eda
def test_native_slang(tmp_path, capsys):
    """Elaborate the real published SystemVerilog package and module with Slang."""
    slang = shutil.which("slang")
    if slang is None:
        pytest.skip("Slang executable is unavailable")
    generate(tmp_path, capsys, publish=True)
    core = Path(tmp_path) / "design/rtl/core"
    subprocess.run([slang, "--top", "controller", str(core / "controller_pkg.sv"),
                    str(core / "controller.sv")], check=True, capture_output=True, text=True)


@pytest.mark.eda
def test_fsm_core_with_native_top(tmp_path, capsys):
    """Use published FSM RTL as the selected core of a CSR-free native RTL Top."""
    if shutil.which("slang") is None:
        pytest.skip("Slang executable is unavailable")
    cli, _, _ = generate(tmp_path, capsys, publish=True)
    common = ["--ws", str(tmp_path), "--isolated"]
    for args in (["config", "--init", "--name", "fsm_ip", "--core-file", "controller.sv",
                  "--core-module", "controller"], ["config", "--validate"],
                 ["rtl", "--validate"], ["rtl", "--top", "--itf", "reg_iface"],
                 ["flist", "--run", "--itf", "reg_iface"],
                 ["graph", "--run", "--itf", "reg_iface"]):
        code = cli([*args, *common])
        assert code == 0, capsys.readouterr()
    top = tmp_path / "design/rtl/interfaces/reg_iface/fsm_ip.sv"
    text = top.read_text()
    assert "controller_pkg" in text and "controller u_core" in text and "state_o" in text


def test_published_core_acceptance_and_freshness(tmp_path, capsys):
    """Use actual Config and RTL acceptance, and stale it only on a changed core."""
    cli, fsm_args, _ = generate(tmp_path, capsys, publish=True)
    common = ["--ws", str(tmp_path), "--isolated", "--json"]
    for args in (["config", "--init", "--name", "fsm_ip", "--core-file", "controller.sv",
                  "--core-module", "controller"], ["config", "--validate"], ["rtl", "--validate"]):
        assert cli([*args, *common]) == 0
        result = json.loads(capsys.readouterr().out)
    assert result["core_module"] == "controller" and result["freshness"] == "CLEAN"
    csv = tmp_path / "design/rtl/fsm/controller/controller.csv"
    csv.write_text(csv.read_text().replace("BUSY,1", "BUSY,0"))
    for args in ([*fsm_args, "--validate"], [*fsm_args, "--run", "--publish-rtl"]):
        assert cli(args) == 0
        capsys.readouterr()
    assert cli(["rtl", "--summary", *common]) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "STALE"
    assert cli(["rtl", "--validate", *common]) == 0
    assert json.loads(capsys.readouterr().out)["freshness"] == "CLEAN"
