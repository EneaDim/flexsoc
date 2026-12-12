"""Exercise the real SoC CLI/API/Executor/Task lifecycle in isolated workspaces."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import shutil
from pathlib import Path

import pytest

from flexsoc.interfaces.cli.main import app

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/uart_tlul"


def invoke(capsys, *args, expected=0):
    """Run the actual public command and observe its exit status and output."""
    status = app(list(map(str, args)))
    captured = capsys.readouterr()
    assert status == expected, (args, captured.out, captured.err)
    return captured.out


def snapshot(run, *, command_logs=True):
    """Capture bytes and mtimes; optionally exclude operational command transcripts only."""
    return {path.relative_to(run).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in run.rglob("*") if path.is_file()
            and (command_logs or not path.is_relative_to(run / ".fx/logs"))}


def prepare(capsys, run):
    """Create and accept a SoC Config before the composition lifecycle."""
    invoke(capsys, "config", "--init", "--kind", "soc", "--name", "demo_soc", "--ws", run, "--isolated")
    shutil.copyfile(FIXTURE / "settings.json", run / ".fx/settings.json")
    invoke(capsys, "config", "--validate", "--ws", run, "--isolated")


def setup(capsys, run, interface="tlul"):
    """Execute the real scaffold producer with explicitly selected releases."""
    return json.loads(invoke(capsys, "soc", "--setup", "--ws", run, "--itf", interface,
                             "--ip", "uart0=uart/1.0.0", "--ip", "gpio0=gpio/1.0.0",
                             "--ip", "timer0=rv_timer/1.0.0", "--host", "uart0", "--json"))


@pytest.mark.parametrize("interface", ("tlul", "reg_iface", "axi_lite"))
def test_setup_views_and_conflicting_options(tmp_path, capsys, monkeypatch, interface):
    """Ensure setup preserves edits and views neither accept nor persist preferences."""
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    run = tmp_path / "run"
    prepare(capsys, run)
    created = setup(capsys, run, interface)
    assert created["status"] == "CREATED"
    assert created["composition_evidence"]["integrity"] == "MISSING"
    assert created["import_evidence"]["integrity"] == "MISSING"
    assert not (run / "design/rtl").exists()
    path = run / "design/soc/soc.hjson"
    path.write_text(path.read_text() + "\n// Preserve this authored edit.\n")
    before = snapshot(run)
    assert setup(capsys, run, interface)["status"] == "EXISTS"
    assert json.loads(invoke(capsys, "soc", "--show", "--ws", run, "--json"))["status"] == "READ"
    assert "FlexSoC SoC" in invoke(capsys, "soc", "--summary", "--ws", run, "--plain", "--isolated")
    assert snapshot(run) == before
    technical_before = snapshot(run, command_logs=False)
    for args in (("--setup", "--show"), ("--import",), ("--show", "--library", ROOT / "hw/ips"),
                 ("--show", "--itf", "tlul"), ("--run", "--show"), ("--force",)):
        invoke(capsys, "soc", "--ws", run, *args, expected=2)
    # Invalid execution requests may retain a diagnostic transcript.
    assert snapshot(run, command_logs=False) == technical_before
    help_text = invoke(capsys, "soc", "-h")
    for section in ("WORKFLOW", "QUICK START", "FILES / RESULTS", "LIMITATIONS / PREREQUISITES"):
        assert section in help_text


@pytest.mark.parametrize("interface", ("tlul", "reg_iface", "axi_lite"))
def test_real_import_and_acceptance(tmp_path, capsys, interface):
    """Import actual packages, accept authored HJSON and detect stale/corrupt state."""
    pytest.importorskip("hjson", reason="pinned HJSON dependency is required for the native lifecycle")
    run = tmp_path / "run"
    prepare(capsys, run)
    setup(capsys, run, interface)
    fixture = FIXTURE.parent / f"uart_{interface}"
    for name in ("soc.hjson", "xbar.hjson"):
        shutil.copyfile(fixture / name, run / "design/soc" / name)
    command = ("soc", "--ws", run)
    invoke(capsys, *command, "--validate", expected=1)
    imported = json.loads(invoke(capsys, *command, "--import", "--library", ROOT / "hw/ips",
                                 "--project-root", ROOT, "--json"))
    assert imported["status"] == "IMPORTED"
    assert imported["import_applicability"] == "MATCHED"
    assert imported["imports"]["instances"]["uart0"]["scope"] == "SCOPE_GAP"
    assert imported["composition_evidence"]["integrity"] == "MISSING"
    accepted = json.loads(invoke(capsys, *command, "--validate", "--json"))
    assert accepted["status"] == "VALIDATED"
    assert accepted["composition_evidence"]["state"] == "ACCEPTED"
    assert accepted["composition_evidence"]["freshness"] == "CLEAN"
    assert accepted["qualification"] == accepted["rtl_generation"] == "NOT_RUN"
    if interface == "tlul":
        pytest.importorskip("mako")
    generated = json.loads(invoke(capsys, *command, "--run", "--project-root", ROOT, "--json"))
    assert generated["status"] == "GENERATED"
    assert generated["generation_evidence"]["state"] == "RECORDED"
    assert generated["generation_evidence"]["freshness"] == "CLEAN"
    assert generated["generation_evidence"]["integrity"] == "VERIFIED"
    variant = run / "design/rtl/interfaces" / interface
    assert (variant / "demo_soc.sv").is_file() and (variant / "xbar/xbar_main.sv").is_file()
    assert not (variant / "flist").exists()
    assert {path.name for path in (variant / "xbar").iterdir()} == {"xbar_main.sv", {"tlul": "tl_main_pkg.sv", "reg_iface": "reg_main_pkg.sv", "axi_lite": "axi_lite_main_pkg.sv"}[interface]}
    assert not (variant / "sources.f").exists() and not (run / "design/soc/logs").exists()
    meta = run / ".fx/soc" / interface
    assert {path.name for path in meta.iterdir()} == ({"tlgen.hjson", "provenance.json"} if interface == "tlul" else {"provenance.json"})
    assert (run / ".fx/rtl" / interface / "inputs.f").is_file()
    log = run / json.loads((meta / "provenance.json").read_text())["log"]
    assert log.parent == run / ".fx/soc/logs"
    expected_log = "exit=0" if interface == "tlul" else f"Rendered {interface} RTL"
    assert expected_log in log.read_text()
    assert log.relative_to(run).as_posix() in generated["generation_evidence"]["outputs"]
    assert len(list(log.parent.glob("*.log"))) == 1
    invoke(capsys, *command, "--run", expected=1)
    invoke(capsys, *command, "--run", "--force", "--project-root", ROOT)
    assert len(list(log.parent.glob("*.log"))) == 2 and log.is_file()
    latest = run / json.loads((meta / "provenance.json").read_text())["log"]
    assert latest != log
    saved = latest.read_bytes()
    latest.write_bytes(saved + b"modified native log\n")
    invoke(capsys, *command, "--run", "--force", "--project-root", ROOT, expected=1)
    latest.write_bytes(saved)
    generated_path = variant / "demo_soc.sv"
    original_top = generated_path.read_bytes()
    generated_path.write_bytes(original_top + b"// authored edit\n")
    invoke(capsys, *command, "--run", "--force", "--project-root", ROOT, expected=1)
    assert generated_path.read_bytes().endswith(b"// authored edit\n")
    generated_path.write_bytes(original_top)
    before = snapshot(run)
    invoke(capsys, *command, "--show", "--json")
    assert snapshot(run) == before
    xbar = run / "design/soc/xbar.hjson"
    document = json.loads(xbar.read_text())
    document["nodes"][1]["addr_range"][0]["base_addr"] = "0x80002000"
    xbar.write_text(json.dumps(document))
    stale = json.loads(invoke(capsys, *command, "--show", "--json"))
    assert stale["composition_evidence"]["freshness"] == "STALE"
    assert stale["generation_evidence"]["freshness"] == "STALE"
    invoke(capsys, *command, "--run", "--force", expected=1)
    assert stale["import_evidence"]["freshness"] == "CLEAN"
    assert stale["import_applicability"] == "MATCHED"
    assert json.loads(invoke(capsys, *command, "--validate", "--json"))["status"] == "VALIDATED"
    path = run / "design/soc/soc.hjson"
    original = path.read_text()
    edited = json.loads(original)
    edited["instances"][0]["parameters"]["EnableHost"] = 0
    path.write_text(json.dumps(edited))
    changed = json.loads(invoke(capsys, *command, "--show", "--json"))
    assert changed["import_applicability"] == "REIMPORT_REQUIRED"
    assert changed["import_evidence"]["freshness"] == "CLEAN"
    invoke(capsys, *command, "--validate", expected=1)
    path.write_text(original)
    record = Path(accepted["import_evidence"]["record"])
    record.write_text("{}\n")
    before = snapshot(run)
    shown = json.loads(invoke(capsys, *command, "--show", "--json"))
    assert shown["import_evidence"]["integrity"] == "CORRUPT"
    assert shown["composition_evidence"]["freshness"] == "STALE"
    assert snapshot(run) == before
    technical_before = snapshot(run, command_logs=False)
    invoke(capsys, *command, "--validate", expected=1)
    assert snapshot(run, command_logs=False) == technical_before


@pytest.mark.parametrize("interface", ("tlul", "reg_iface", "axi_lite", "axi"))
def test_generic_setup_remembered_interface_and_partial_recovery(tmp_path, capsys, monkeypatch, interface):
    """Select the fabric once and restore a missing scaffold without replacing authored bytes."""
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    run = tmp_path / "run"
    prepare(capsys, run)
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    invoke(capsys, "config", "--itf", interface)
    invoke(capsys, "soc", "--setup")
    folder = run / "design/soc"
    soc, xbar = folder / "soc.hjson", folder / "xbar.hjson"
    assert '"protocol": "' + interface + '"' in xbar.read_text()
    assert '"instances": []' in soc.read_text()
    assert 'uart' not in soc.read_text().lower()
    for retained, missing in ((soc, xbar), (xbar, soc)):
        retained.write_text(retained.read_text() + "\n// User edit.\n")
        original = retained.read_bytes(), retained.stat().st_mtime_ns
        missing.unlink()
        invoke(capsys, "soc", "--setup")
        assert missing.is_file()
        assert (retained.read_bytes(), retained.stat().st_mtime_ns) == original
    before = snapshot(run)
    invoke(capsys, "soc", "--setup")
    invoke(capsys, "soc", "--summary")
    assert snapshot(run) == before
    preferences = json.loads((run / ".fx/cli_settings.json").read_text())
    assert preferences["shared"]["itf"] == interface
    invoke(capsys, "soc", "--setup", "--isolated", expected=2)


def test_model_setup_before_complete_soc_topology(tmp_path, capsys):
    """Create native Python model and tests without a valid fabric or imported RTL."""
    run = tmp_path / "run"
    prepare(capsys, run)
    invoke(capsys, "soc", "--setup", "--itf", "reg_iface", "--ws", run)
    invoke(capsys, "model", "--setup", "--lang", "python", "--ws", run)
    invoke(capsys, "mtest", "--setup", "--ws", run)
    assert (run / "design/model/demo_soc_model.py").is_file()
    assert (run / "dv/model/demo_soc_model_tests.py").is_file()
    assert not (run / "design/rtl").exists()
    assert not (run / ".fx/evidence/design/soc").exists()


@pytest.mark.parametrize("kind", ("ip", "soc"))
def test_saved_interface_used_by_structural_views(tmp_path, capsys, monkeypatch, kind):
    """Use the same selected physical interface in IP/SoC structural CLI readers."""
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    run = tmp_path / "run"
    if kind == "soc":
        prepare(capsys, run)
    else:
        invoke(capsys, "config", "--init", "--name", "demo", "--ws", run)
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    invoke(capsys, "config", "--itf", "tlul")
    if kind == "soc":
        invoke(capsys, "soc", "--setup")
    # These are genuine readers, not fabricated successful analysis reports.
    for stage in ("flist", "graph", "sdc", "cdc", "rdc"):
        data = json.loads(invoke(capsys, stage, "--summary", "--json"))
        assert data["interface"] == "tlul", (stage, data)
    data = json.loads(invoke(capsys, "lint", "--summary", "--json"))
    assert data["filters"]["interface"] == "tlul"
    before = snapshot(run)
    for stage in ("flist", "graph", "sdc", "lint", "cdc", "rdc"):
        invoke(capsys, stage, "--summary")
    assert snapshot(run) == before
