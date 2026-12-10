"""Exercise Spec's real public CLI through API, Executor, Task, and Evidence."""
from tests.support.cli import CLIClient
from scripts.run_ip_flow import seed_fixture

import hashlib
import json
from pathlib import Path

import pytest



def invoke(domain, *args, expected=0):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(domain, *args).require(expected).stdout


def test_spec_setup_edit_validate_show_and_force(tmp_path):
    """Scaffold, edit, accept and optionally replace authored documents."""
    run = tmp_path / "runs/dev"
    created = json.loads(invoke("spec", "--ws", run, "--setup", "--json"))
    assert created["status"] == "CREATED" and created["changed"]
    assert (created["freshness"], created["integrity"]) == ("UNKNOWN", "MISSING")
    evidence = run / ".flexsoc/evidence/spec/evidence.json"
    seal = evidence.with_suffix(".sha256")
    assert not evidence.exists() and not seal.exists()
    invoke("spec", "--validate", "--ws", run)
    assert evidence.exists() and seal.exists()
    files = [run / "spec" / name for name in
             ("cds.md", "tds.md", "requirements.yaml", "testplan.yaml")]
    assert all(p.is_file() for p in files)
    assert "Technical design specification" in files[1].read_text()

    files[1].write_text(files[1].read_text() + "\nEdited by the user.\n")
    original_evidence = evidence.read_bytes()
    summary = json.loads(invoke("spec", "--ws", run, "--summary", "--json"))
    assert summary["freshness"] == "STALE"
    assert evidence.read_bytes() == original_evidence
    invoke("spec", "--ws", run, "--setup")
    assert "Edited by the user." in files[1].read_text()
    assert evidence.read_bytes() == original_evidence

    accepted = json.loads(invoke("spec", "--ws", run, "--validate", "--json"))
    assert (accepted["status"], accepted["freshness"]) == ("VALIDATED", "CLEAN")
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (*files, evidence, seal)}
    shown = json.loads(invoke("spec", "--ws", run, "--show", "--json"))
    assert len(shown["files"]) == 4
    invoke("spec", "--ws", run, "--summary")
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before} == before

    invoke("spec", "--ws", run, "--setup", "-f")
    assert "Edited by the user." not in files[1].read_text()
    assert json.loads(invoke("spec", "--ws", run, "--show", "--json"))["freshness"] == "STALE"



@pytest.mark.parametrize("profile", ("gpio", "rv_timer", "uart", "ethernet"))
def test_peripheral_spec_scaffold_is_replaced_by_complete_authored_inputs(tmp_path, profile):
    """Report scaffold gaps without accepting them; validate complete fixture sources."""
    run = tmp_path / profile
    created = json.loads(invoke("spec", "--setup", "--ws", run, "--json"))
    assert created["status"] == "CREATED" and created["evidence_state"] == "MISSING"
    assert created["issues"] and not created["errors"]
    assert not created["requirements"] and not created["testpoints"]
    scaffold = {Path(name): hashlib.sha256(Path(name).read_bytes()).hexdigest()
                for name in created["files"]}
    seed_fixture(run, profile, "spec", scaffold_hashes=scaffold)
    accepted = json.loads(invoke("spec", "--validate", "--ws", run, "--json"))
    assert accepted["status"] == "VALIDATED" and accepted["evidence_state"] == "CLEAN"
    assert accepted["requirements"] and accepted["testpoints"]
    assert not accepted["issues"] and not accepted["errors"]


def test_partial_setup_preserves_existing_edits_and_acceptance(tmp_path):
    """Replacing missing templates must not silently accept edited documents."""
    run = tmp_path / "runs/dev"
    invoke("spec", "--setup", "--ws", run)
    invoke("spec", "--validate", "--ws", run)
    tds = run / "spec/tds.md"
    tds.write_text("authored changes\n")
    (run / "spec/testplan.yaml").unlink()
    invoke("spec", "--setup", "--ws", run)
    assert tds.read_text() == "authored changes\n"
    assert (run / "spec/testplan.yaml").exists()
    assert json.loads(invoke("spec", "--summary", "--json", "--ws", run))["freshness"] == "STALE"


def test_config_spec_evidence_isolation_with_public_cli(tmp_path, monkeypatch):
    """Config and Spec accept independent files, even after Spec edits."""
    run = tmp_path / "runs/dev"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    invoke("config", "--init", "--ws", run, "--name", "uart")
    invoke("config", "--select", run)
    invoke("config", "--validate")
    invoke("spec", "--setup")
    assert "# uart" in (run / "spec/cds.md").read_text()
    invoke("spec", "--validate")
    (run / "spec/cds.md").write_text("# edited customer requirements\n")
    assert json.loads(invoke("spec", "--summary", "--json"))["freshness"] == "STALE"
    assert json.loads(invoke("config", "--summary", "--json"))["freshness"] == "CLEAN"
    invoke("spec", "--validate")
    assert json.loads(invoke("spec", "--show", "--json"))["freshness"] == "CLEAN"
    records = json.loads(invoke("evidence", "--show", "--json", "--ws", run))["stages"]
    stages = {entry["stage"]: entry for entry in records}
    assert stages["config"]["freshness"] == stages["spec"]["freshness"] == "CLEAN"
    assert not (run / "design").exists() and not (run / "dv").exists()


def test_config_force_only_replaces_settings_and_never_accepts(tmp_path):
    """Only explicit force replaces existing Config and leaves acceptance stale."""
    run = tmp_path / "runs/dev"
    invoke("config", "--init", "--ws", run, "--name", "original")
    invoke("config", "--validate", "--ws", run)
    invoke("config", "--init", "--ws", run, "--name", "other", expected=1)
    invoke("config", "--init", "-f", "--ws", run, "--name", "replacement")
    shown = json.loads(invoke("config", "--show", "--ws", run, "--json"))
    assert shown["values"]["name"] == "replacement"
    assert shown["freshness"] == "STALE"
    invoke("config", "--force", "--name", "bad", "--ws", run, expected=2)
    assert not (run / "spec").exists()


def test_spec_missing_documents_and_unsafe_symlink(tmp_path):
    """Partial validation reports gaps; setup will not follow a symlink."""
    run = tmp_path / "runs/dev"
    invoke("spec", "--setup", "--ws", run)
    (run / "spec/cds.md").unlink()
    result = json.loads(invoke("spec", "--validate", "--ws", run, "--json"))
    assert result["status"] == "VALIDATED" and any("cds.md" in issue for issue in result["issues"])
    external = tmp_path / "outside.md"
    external.write_text("outside\n")
    (run / "spec/cds.md").symlink_to(external)
    invoke("spec", "--setup", "-f", "--ws", run, expected=1)
    assert external.read_text() == "outside\n"


def test_multi_spec_describes_three_clock_domains_and_synchronous_enable(tmp_path):
    """Authored Multi fixture must describe RX/CFG/DSP without claiming RTL exists."""
    run = tmp_path / "multi"
    seed_fixture(run, "multi", "spec")
    cds = (run / "spec/cds.md").read_text()
    tds = (run / "spec/tds.md").read_text()
    req = (run / "spec/requirements.yaml").read_text()
    plan = (run / "spec/testplan.yaml").read_text()
    for clock in ("clk_tx_i", "clk_adc_i", "clk_dsp_i"):
        assert clock in tds and clock in cds
    assert "prim_fifo_async" in tds
    assert "There is no generated clock" in tds
    assert "without reordering" in req
    assert "async_clocks" in plan
    assert json.loads(invoke("spec", "--validate", "--ws", run, "--json"))["status"] == "VALIDATED"
    paths = [run / "spec" / name for name in ("cds.md", "tds.md", "requirements.yaml", "testplan.yaml")]
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}
    invoke("spec", "--show", "--ws", run, "--json")
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths} == before


def test_documentary_spec_inventory_and_structured_validation(tmp_path):
    """Accept opaque documents, detect changes, and reject malformed allocations."""
    run = tmp_path / "run"
    spec = run / "spec"
    customer = spec / "cds/targets.xlsx"
    customer.parent.mkdir(parents=True)
    customer.write_bytes(b"opaque customer workbook bytes\x00\xff")
    result = json.loads(invoke("spec", "--validate", "--ws", run, "--json"))
    assert result["status"] == "VALIDATED" and result["freshness"] == "CLEAN"
    assert result["files"] == [str(customer)] and result["issues"]
    invoke("spec", "--setup", "--ws", run)
    assert not (spec / "cds.md").exists()
    assert customer.read_bytes() == b"opaque customer workbook bytes\x00\xff"
    invoke("spec", "--setup", "--force", "--ws", run)
    assert not (spec / "cds.md").exists()
    assert customer.read_bytes() == b"opaque customer workbook bytes\x00\xff"
    invoke("spec", "--validate", "--ws", run)
    evidence = run / ".flexsoc/evidence/spec/evidence.json"
    original = evidence.read_bytes()
    for content in ("requirements: []\nrequirements: []\n",
                    "requirements: [\n",
                    "requirements:\n- id: REQ-1\n  spec_refs: [TDS-001]\n- id: REQ-1\n  spec_refs: [TDS-001]\n"):
        (spec / "requirements.yaml").write_text(content)
        result = json.loads(invoke("spec", "--validate", "--ws", run, "--json", expected=1))
        assert result["status"] == "INVALID" and result["errors"]
        assert evidence.read_bytes() == original
        assert json.loads(invoke("spec", "--show", "--ws", run, "--json"))["errors"]
    invoke("spec", "--setup", "--force", "--ws", run)
    invoke("spec", "--validate", "--ws", run)
    original = evidence.read_bytes()
    customer.write_bytes(b"changed")
    assert json.loads(invoke("spec", "--show", "--ws", run, "--json"))["freshness"] == "STALE"
    customer.unlink()
    assert json.loads(invoke("spec", "--show", "--ws", run, "--json"))["freshness"] == "STALE"
    assert evidence.read_bytes() == original


def test_empty_spec_reports_missing_without_writes(tmp_path):
    """An absent bundle is an observable gap, not an accepted empty record."""
    run = tmp_path / "empty"
    result = json.loads(invoke("spec", "--validate", "--ws", run, "--json"))
    assert result["status"] == "MISSING" and not result["files"] and result["issues"]
    assert not (run / ".flexsoc/evidence/spec").exists()
