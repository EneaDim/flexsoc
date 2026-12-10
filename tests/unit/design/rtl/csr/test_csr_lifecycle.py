"""Exercise CSR lifecycle through the public FlexSoC CLI."""
from __future__ import annotations
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings

import json
import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI


def test_csr_scaffold_acceptance_and_read_only_views(tmp_path, capsys, monkeypatch):
    """Create HJSON, accept an edit, and preserve files during summary/show."""
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo", "--version", "1.0.0"]) == 0
    assert cli(["csr", "--setup"]) == 0
    source = run / "design/rtl/csr/demo.hjson"
    assert source.is_file()
    assert cli(["csr", "--show", "--json"]) == 0
    capsys.readouterr()
    assert not (run / ".flexsoc/evidence/design/rtl/csr/evidence.json").exists()
    pytest.importorskip("hjson")
    assert cli(["csr", "--validate"]) == 0
    capsys.readouterr()
    original = source.read_bytes()
    source.write_bytes(original + b"\n// user edit\n")
    assert cli(["csr", "--summary"]) == 0
    assert "STALE" in capsys.readouterr().out
    assert cli(["csr", "--validate"]) == 0
    capsys.readouterr()
    before = {p: p.stat().st_mtime_ns for p in (source, run / ".flexsoc/evidence/design/rtl/csr/evidence.json")}
    assert cli(["csr", "--show", "--json"]) == 0
    observed = json.loads(capsys.readouterr().out)
    assert observed["freshness"] == "CLEAN"
    assert observed["integrity"] == "VERIFIED"
    assert before == {p: p.stat().st_mtime_ns for p in before}
    assert cli(["csr", "--setup"]) == 0
    assert source.read_bytes() == original + b"\n// user edit\n"


def test_csr_multi_scaffold_and_missing_generator(tmp_path, monkeypatch, capsys):
    """Preserve two authored banks and report a failed external generator."""
    run = tmp_path / "multi"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "ethernet", "--version", "1.0.0"]) == 0
    seed_fixture(run, "multi", 'design/rtl/csr', name="ethernet")
    settings = run / ".flexsoc/settings.json"
    data = json.loads(settings.read_text())
    data.update(csr_banks=fixture_settings("multi", name="ethernet")["csr_banks"])
    if not data.get("clock_domains"):
        data["clock_domains"] = fixture_settings("multi", name="ethernet")["clock_domains"]
    settings.write_text(json.dumps(data))
    assert cli(["csr", "--setup"]) == 0
    assert sorted(p.name for p in (run / "design/rtl/csr").glob("*.hjson")) == ["ethernet_adc.hjson", "ethernet_dsp.hjson"]
    pytest.importorskip("hjson")
    assert cli(["csr", "--validate"]) == 0
    # A project without a vendored RegGen cannot generate technical outputs.
    monkeypatch.chdir(tmp_path)
    assert cli(["csr", "--rtl"]) != 0
    assert not (run / "design/rtl/csr/rtl/ethernet_adc_reg_core.sv").exists()


def test_csr_generation_records_outputs_and_stale_sources(tmp_path, monkeypatch, capsys):
    """Publish each generator result and detect edited HJSON through public views."""
    import importlib.util
    import shutil
    import subprocess

    import pytest

    repository = TEST_REPOSITORY
    if not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen is unavailable")
    missing = [module for module in ("hjson", "mako", "mistletoe")
               if importlib.util.find_spec(module) is None]
    if missing:
        pytest.skip("RegGen Python dependencies unavailable: " + ", ".join(missing))
    monkeypatch.chdir(repository)
    run = tmp_path / "workspace" / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo", "--version", "1.0.0"]) == 0
    seed_fixture(run, "single", 'design/rtl/csr', name="demo")
    assert cli(["csr", "--validate"]) == 0
    for action in ("--rtl", "--sw", "--doc", "--export"):
        assert cli(["csr", action]) == 0
    source = run / "design/rtl/csr/demo.hjson"
    generated = run / "design/rtl/csr"
    assert (generated / "rtl/demo_reg_core.sv").exists()
    assert (generated / "sw/demo_regs.h").exists()
    assert (generated / "doc/demo.md").exists()
    assert (generated / "rdl/demo.rdl").exists()
    assert (generated / "sw/demo.c").exists()
    assert (generated / "sw/demo.h").exists()
    assert not list((generated / "sw").glob("*_mmio.*"))
    assert cli(["csr", "--show", "--json"]) == 0
    capsys.readouterr()
    # A standalone JSON view is used to inspect all four independent producers.
    assert cli(["csr", "--show", "--json"]) == 0
    payload = capsys.readouterr().out
    data = json.loads(payload[payload.find("{\n"):])
    assert all(item["record"] == "RECORDED" and item["freshness"] == "CLEAN"
               for action, item in data["generations"].items() if action != "py")
    if shutil.which("cc"):
        subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-fsyntax-only", str(generated / "sw/demo.c")], check=True)
    source.write_text(source.read_text(encoding="utf-8") + "\n// changed\n", encoding="utf-8")
    assert cli(["csr", "--show", "--json"]) == 0
    payload = capsys.readouterr().out
    data = json.loads(payload[payload.find("{\n"):])
    assert data["freshness"] == "STALE"
    assert all(item["freshness"] == "STALE" for action, item in data["generations"].items() if action != "py")
    assert cli(["csr", "--rtl"]) != 0
    assert cli(["csr", "--validate"]) == 0
    assert cli(["csr", "--rtl", "--force"]) == 0


def test_csr_inventory_new_bank_and_invalid_acceptance(tmp_path):
    """A new bank invalidates the accepted set; invalid syntax cannot replace it."""
    pytest.importorskip("hjson")
    from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
    from flexsoc.tasks.design.rtl.csr.csr import CSRRequest, CSRTask

    run = tmp_path / "run"
    ConfigTask(ConfigRequest("init", run, {"name": "demo"})).run()
    def task(action):
        """Execute a CSR action in the isolated test workspace."""
        return CSRTask(CSRRequest(action, run)).run()
    assert task("setup").integrity == "MISSING"
    assert task("validate").status == "VALIDATED"
    record = run / ".flexsoc/evidence/design/rtl/csr/evidence.json"
    previous = record.read_bytes()
    bank = run / "design/rtl/csr/aux.hjson"
    bank.write_text('{name: "aux", registers: []}')
    assert task("show").freshness == "STALE"
    bank.write_text('{name: "aux", registers: [}')
    assert task("validate").status == "INVALID"
    assert record.read_bytes() == previous
    bank.write_text('{name: "aux", name: "aux", registers: []}')
    assert task("validate").status == "INVALID"
    assert record.read_bytes() == previous


def test_csr_setup_and_new_bank_inventory_without_reggen(tmp_path):
    """Exercise inventory and scaffold ownership without claiming HJSON validation."""
    from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
    from flexsoc.tasks.core.evidence.evidence import EvidenceRequest, EvidenceTask
    from flexsoc.tasks.design.rtl.csr.csr import CSRRequest, CSRTask

    run = tmp_path / "run"
    ConfigTask(ConfigRequest("init", run, {"name": "demo"})).run()
    task = CSRTask(CSRRequest("setup", run))
    assert task.run().integrity == "MISSING"
    # This is an Evidence inventory test, not a CSR parser or RegGen test.
    source = task.banks.sources()[0]
    relative = source.relative_to(run).as_posix()
    EvidenceTask(EvidenceRequest(run, "accept", "design/rtl/csr", {relative: source})).run()
    bank = source.with_name("aux.hjson")
    bank.write_text('{name: "aux", registers: []}')
    assert CSRTask(CSRRequest("show", run)).run().freshness == "STALE"
    assert CSRTask(CSRRequest("setup", run)).run().status == "PRESERVED"
    assert bank.read_text() == '{name: "aux", registers: []}'
