"""Exercise Evidence through the real fx -> API -> Executor -> Task path."""
from tests.support.cli import CLIClient

import json

from flexsoc.tasks.core.evidence.evidence import EvidenceRequest, EvidenceTask


def invoke(domain, *arguments):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(domain, *arguments).require().stdout


def test_empty_run_and_standalone_model_are_not_failures(tmp_path):
    """An absent Spec and independent producer evidence never block reading."""
    run = tmp_path / "runs" / "dev"
    empty = json.loads(invoke("evidence", "--ws", run, "--json"))
    assert empty["stages"] == []
    assert not run.exists()

    model = run / "design/model/model.py"
    model.parent.mkdir(parents=True)
    model.write_text("print('model')\n", encoding="utf-8")
    output = run / "design/model/generated.py"
    output.write_text("generated\n", encoding="utf-8")
    recorded = EvidenceTask(EvidenceRequest(run, "record", "design/model",
                                 {"design/model/model.py": model},
                                 {"design/model/generated.py": output})).run()
    assert recorded.entries[0].state == "RECORDED"
    shown = json.loads(invoke("evidence", "--show", "--json", "--ws", run))
    rows = {row["stage"]: row for row in shown["stages"]}
    assert rows["design/model"]["freshness"] == "CLEAN"
    assert "design/model/generated.py" in rows["design/model"]["outputs"]
    output.write_text("edited\n", encoding="utf-8")
    changed = json.loads(invoke("evidence", "--show", "--json", "--ws", run))
    model_row = next(row for row in changed["stages"] if row["stage"] == "design/model")
    assert model_row["freshness"] == "STALE"
    assert model_row["integrity"] == "VERIFIED"
    assert set(rows) == {"design/model"}


def test_config_acceptance_stale_corrupt_and_read_only(tmp_path):
    """Only Config validate accepts; Evidence reads observe state and preserve mtimes."""
    run = tmp_path / "runs/dev"
    invoke("config", "--init", "--ws", run, "--name", "uart")
    assert not (run / ".fx/evidence").exists()
    invoke("config", "--validate", "--ws", run)
    evidence = run / ".fx/evidence/config/evidence.json"
    seal = evidence.with_suffix(".sha256")
    config = run / ".fx/settings.json"
    original = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (config, evidence, seal)}
    first = json.loads(invoke("evidence", "--show", "--json", "--ws", run))
    assert next(row for row in first["stages"] if row["stage"] == "config")["freshness"] == "CLEAN"
    invoke("evidence", "--summary", "--ws", run)
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in original} == original

    invoke("config", "--version", "0.2.0", "--ws", run)
    changed = json.loads(invoke("evidence", "--show", "--json", "--ws", run))
    config_row = next(row for row in changed["stages"] if row["stage"] == "config")
    assert config_row["freshness"] == "STALE" and config_row["integrity"] == "VERIFIED"
    invoke("config", "--validate", "--ws", run)
    assert "CLEAN" in invoke("evidence", "--summary", "--ws", run)
    evidence.write_text("{}\n", encoding="utf-8")
    corrupt = json.loads(invoke("evidence", "--ws", run, "--json"))
    assert next(row for row in corrupt["stages"] if row["stage"] == "config")["integrity"] == "CORRUPT"


def test_two_runs_have_independent_evidence(tmp_path):
    """Inspect independent run records without changing another run."""
    first = tmp_path / "runs/first"
    second = tmp_path / "runs/second"
    invoke("config", "--init", "--ws", first, "--name", "one")
    invoke("config", "--validate", "--ws", first)
    invoke("config", "--init", "--ws", second, "--name", "two")
    first_rows = invoke("evidence", "--ws", first, "--summary").splitlines()
    second_rows = invoke("evidence", "--ws", second, "--summary").splitlines()
    assert ["config", "1", "1", "CLEAN"] in [row.split() for row in first_rows]
    assert "No evidence records" in second_rows
    assert "MISSING" not in "\n".join(second_rows)


def test_record_rejects_outside_run_and_preserves_data(tmp_path):
    """Reject path escape before publishing a record or its SHA seal."""
    import pytest
    run = tmp_path / "run"
    outside = tmp_path / "external.py"
    outside.write_text("external\n", encoding="utf-8")
    with pytest.raises(ValueError):
        EvidenceTask(EvidenceRequest(run, "record", "design/model", {"../external.py": outside})).run()
    assert not (run / ".fx/evidence").exists()


def test_nested_stage_records_and_read_only_inventory(tmp_path):
    """A nested RTL stage owns one sealed record without requiring Spec or Model."""
    run = tmp_path / "runs/dev"
    source = run / "design/rtl/csr/regs.sv"
    source.parent.mkdir(parents=True)
    source.write_text("module regs; endmodule\n", encoding="utf-8")
    stage = "design/rtl/csr"
    result = EvidenceTask(EvidenceRequest(run, "record", stage,
                          {"design/rtl/csr/regs.sv": source})).run()
    record = run / ".fx/evidence/design/rtl/csr/evidence.json"
    assert result.entries[0].record == record
    seal = record.with_suffix(".sha256")
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (record, seal)}
    summary = json.loads(invoke("evidence", "--summary", "--json", "--ws", run))
    entries = {entry["stage"]: entry for entry in summary["stages"]}
    assert entries[stage]["freshness"] == "CLEAN"
    assert set(entries) == {stage}
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before} == before


def test_nested_stage_rejects_unsafe_stage_name(tmp_path):
    """A stage identifier cannot escape the run-local evidence hierarchy."""
    import pytest
    run = tmp_path / "run"
    source = run / "model.py"
    run.mkdir()
    source.write_text("model\n", encoding="utf-8")
    for stage in ("../escape", "/etc", "design//model", "design/./model"):
        with pytest.raises(ValueError):
            EvidenceTask(EvidenceRequest(run, "record", stage, {"model.py": source})).run()
    assert not (run / ".fx").exists()


def test_independent_producer_lifecycles(tmp_path):
    """Real Model and authored RTL acceptance do not invent neighboring records."""
    model = tmp_path / "model_only"
    invoke("model", "--setup", "--lang", "python", "--ws", model)
    invoke("model", "--validate", "--ws", model)
    rows = json.loads(invoke("evidence", "--summary", "--json", "--ws", model))["stages"]
    assert {row["stage"]: row["evidence_state"] for row in rows} == {"design/model": "CLEAN"}
    assert not (model / "spec").exists() and not (model / "design/rtl").exists()

    rtl = tmp_path / "rtl_only"
    invoke("config", "--init", "--name", "demo", "--version", "1.0.0", "--ws", rtl)
    invoke("config", "--validate", "--ws", rtl)
    invoke("rtl", "--setup", "--ws", rtl)
    invoke("rtl", "--validate", "--ws", rtl)
    rows = json.loads(invoke("evidence", "--show", "--json", "--ws", rtl))["stages"]
    assert {row["stage"]: row["evidence_state"] for row in rows} == {
        "config": "CLEAN", "design/rtl": "CLEAN"}
    assert not (rtl / "spec").exists() and not (rtl / "design/model").exists()


def test_qualification_checks_missing_required_record(tmp_path):
    """A clean observed inventory cannot override absent required policy gates."""
    run = tmp_path / "ip"
    invoke("config", "--init", "--name", "demo", "--version", "1.0.0", "--ws", run)
    invoke("config", "--validate", "--ws", run)
    rows = json.loads(invoke("evidence", "--summary", "--json", "--ws", run))["stages"]
    assert {row["stage"]: row["evidence_state"] for row in rows} == {"config": "CLEAN"}
    result = CLIClient().execute("qualify", "--run", "--level", "L1", "--itf", "tlul",
                                 "--ws", run, "--json")
    assert result.exit_code != 0
    decision = result.json()
    assert decision["status"] == "FAILED"
    assert decision["checks"]["Config"] == "PASS"
    assert decision["checks"]["Specification"] == "FAIL"
    assert decision["checks"]["Reference model"] == "FAIL"
    assert not (run / "spec").exists() and not (run / "design").exists()
