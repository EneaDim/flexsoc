"""Verify SDC selection and authored acceptance without manufacturing a Graph."""

from pathlib import Path
from types import SimpleNamespace
import json

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.sdc.sdc import Sdc, SdcRequest, SdcTask
from flexsoc.tasks.dv.rtl.cdc.cdc import CdcRequest
from flexsoc.tasks.dv.rtl.crossing.records import CrossingRecord
from flexsoc.tasks.dv.rtl.rdc.rdc import RdcRequest
from flexsoc.tasks.dv.rtl.dft.dft import DftRequest


@pytest.mark.parametrize("scope, request_type", [("cdc", CdcRequest), ("rdc", RdcRequest), ("dft", DftRequest)])
def test_sdc_selection_and_acceptance(tmp_path, scope, request_type):
    """Keep authored SDC optional and accepted generated files explicitly tracked."""
    run = tmp_path / "ip"
    ConfigTask(ConfigRequest("init", run, {"name": "probe"})).run()
    record = CrossingRecord(request_type("run", run), scope)
    authored = run / "external.sdc"
    authored.write_text("create_clock -name EXT -period 10\n")
    assert record.sdc_path(Path("external.sdc")) == authored
    assert record.sdc_path(authored) == authored
    original = record.inputs()
    assert record.inputs(authored) == {**original, "external.sdc": authored}
    for path in (tmp_path / "outside.sdc", Path("../outside.sdc"), Path("missing.sdc"), Path("settings.json")):
        with pytest.raises(ValueError):
            record.sdc_path(path)
    (run / "link.sdc").symlink_to(authored)
    with pytest.raises(ValueError, match="unsafe"):
        record.sdc_path(Path("link.sdc"))

    sdc = Sdc(SdcRequest("summary", run))
    sdc.constraints.parent.mkdir(parents=True)
    sdc.constraints.write_text(authored.read_text())
    with pytest.raises(ValueError, match="not current and accepted"):
        record.inputs(sdc.constraints)
    SdcTask(SdcRequest("validate", run)).run()
    accepted = EvidenceStore(run).inspect_one(sdc.authored_stage)
    added = set(record.inputs(sdc.constraints)) - set(original)
    assert added == {sdc.relative(sdc.constraints), sdc.relative(accepted.record),
                     sdc.relative(accepted.record.with_suffix(".sha256"))}
    sdc.constraints.write_text("create_clock -name EXT -period 11\n")
    with pytest.raises(ValueError, match="not current and accepted"):
        record.inputs(sdc.constraints)
    assert record.inputs() == original


@pytest.mark.parametrize("scope", ["cdc", "rdc"])
def test_cli_sdc_requires_run(scope, capsys):
    """Reject SDC selection on read-only or review actions before execution."""
    cli = FlexSoCCLI()
    for action in ("--summary", "--validate", "--show", "--docs"):
        assert cli([scope, action, "--sdc", "external.sdc", "--isolated"]) == 2
        assert "--sdc requires --run" in capsys.readouterr().err


@pytest.mark.parametrize("scope, request_type", [("cdc", CdcRequest), ("rdc", RdcRequest), ("dft", DftRequest)])
def test_legacy_intent_is_not_an_analysis_input(tmp_path, scope, request_type):
    """An obsolete authored file must not affect the input inventory or be deleted."""
    run = tmp_path / "ip"
    ConfigTask(ConfigRequest("init", run, {"name": "probe"})).run()
    record = CrossingRecord(request_type("run", run), scope)
    original = record.inputs()
    legacy = run / "dv/rtl/cdc/reg_iface/intent.tcl"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("not a supported declaration\n")
    assert record.inputs() == original
    legacy.write_text("different, equally irrelevant content\n")
    assert record.inputs() == original
    assert legacy.read_text() == "different, equally irrelevant content\n"


@pytest.mark.parametrize("scope, request_type, old_schema, expected", [
    ("cdc", CdcRequest, "v12", "STALE"),
    ("rdc", RdcRequest, "v11", "STALE"),
    ("dft", DftRequest, "v2", "STALE"),
    ("cdc", CdcRequest, "v13", "CLEAN"),
    ("rdc", RdcRequest, "v12", "CLEAN"),
    ("dft", DftRequest, "v3", "CLEAN"),
])
def test_schema_freshness_after_extraction_change(tmp_path, monkeypatch, scope, request_type, old_schema, expected):
    """Check schema policy on sealed component data, not a native elaboration."""
    run = tmp_path / "ip"
    ConfigTask(ConfigRequest("init", run, {"name": "probe"})).run()
    record = CrossingRecord(request_type("summary", run), scope)
    # Isolate schema inspection from the native Graph producer. Seal actual
    # test-only bytes with the real EvidenceStore and keep the closure unchanged.
    inputs = record.inputs()
    for path in inputs.values():
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("component test input\n")
    monkeypatch.setattr(record.graph, "inspect", lambda: SimpleNamespace(status="CLEAN"))
    stage = f"dv/rtl/{scope}/reg_iface"
    summary = run / stage / "summary.json"
    summary.parent.mkdir(parents=True)
    summary.write_text(json.dumps({"schema": f"flexsoc.{scope}.slang.{old_schema}",
                                   "technical_status": "PASS", "checks": []}))
    EvidenceStore(run).publish("record", stage, inputs, {summary.relative_to(run).as_posix(): summary})
    before = summary.read_bytes()
    result = record.inspect()
    assert result["integrity"] == "VERIFIED" and result["freshness"] == expected
    assert result["review"]["status"] == ("STALE" if expected == "STALE" else "PASS")
    assert summary.read_bytes() == before
