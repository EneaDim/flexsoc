"""Exercise the explicit handoff without invoking native ASIC producers."""
from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support, require_support
from pathlib import Path

import pytest

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.dv.rtl.functional.scenario import load_verified_vectors, transfer_verified_vectors
from tests.unit.dv.test_portable_vectors import producer


def workspaces(tmp_path: Path):
    """Use identical authored Config and an independently sealed Model closure."""
    source, target = tmp_path / "source", tmp_path / "trial"
    for run in (source, target):
        config = run / ".fx/settings.json"
        config.parent.mkdir(parents=True)
        config.write_text('{"name":"demo"}\n')
    producer(source)
    return source, target


def test_handoff_preserves_exact_model_closure_and_unrelated_asic_files(tmp_path):
    source, target = workspaces(tmp_path)
    netlist = target / "demo.v"
    netlist.write_text("// Existing physical candidate\n")
    original = load_verified_vectors(source, "impulse", 1)
    transferred = transfer_verified_vectors(source, target, "impulse", 1)
    assert original.data == transferred.data
    for path in original.dependencies:
        copy = target / path.relative_to(source)
        assert copy.read_bytes() == path.read_bytes()
    timestamps = {p: p.stat().st_mtime_ns for p in transferred.dependencies}
    assert transfer_verified_vectors(source, target, "impulse", 1) == transferred
    assert timestamps == {p: p.stat().st_mtime_ns for p in transferred.dependencies}
    assert netlist.read_text() == "// Existing physical candidate\n"


@pytest.mark.parametrize("conflict", ["config", "source", "seal", "extra", "symlink"])
def test_handoff_rejects_conflicts_without_overwriting(tmp_path, conflict):
    source, target = workspaces(tmp_path)
    if conflict == "config":
        (target / ".fx/settings.json").write_text("{}")
    else:
        path = (target / ".fx/evidence/dv/model/evidence.sha256" if conflict == "seal"
                else target / "design/model" / ("extra.py" if conflict == "extra" else "demo.py"))
        path.parent.mkdir(parents=True)
        if conflict == "symlink":
            path.symlink_to(source / "design/model/demo.py")
        else:
            path.write_text("# Different authored bytes\n")
    before = {p: p.read_bytes() for p in target.rglob("*") if p.is_file()}
    with pytest.raises(ValueError):
        transfer_verified_vectors(source, target, "impulse", 1)
    assert before == {p: p.read_bytes() for p in target.rglob("*") if p.is_file()}
    assert not (target / "dv/model/results/summary.json").exists()


def test_handoff_refuses_stale_source(tmp_path):
    source, target = workspaces(tmp_path)
    (source / "design/model/demo.py").write_text("# changed\n")
    with pytest.raises(ValueError, match="current verified"):
        transfer_verified_vectors(source, target, "impulse", 1)
    assert EvidenceStore(target).inspect_one("dv/model").state == "MISSING"


@pytest.mark.parametrize("profile,case,source_stream,sink_stream,case_count,parameters", [
    ("single", "impulse_response", "samples_in", "samples_out", 6, {}),
    ("multi", "interpolation", "adc_in", "symbols_out", 5,
     {"GearboxFactor": 2, "SamplesPerSymbol": 4}),
])
def test_dsp_fixture_replays_native_model_artifact(tmp_path, profile, case, source_stream,
                                                   sink_stream, case_count, parameters):
    """Use native Python Model tests and the real CSR encoder template, not EDA."""
    import json
    from scripts.run_ip_flow import seed_fixture, fixture_settings
    from flexsoc.tasks.config.config import ConfigTask, ConfigRequest
    from flexsoc.tasks.dv.model.tests import ModelTestsTask, ModelTestsRequest
    from flexsoc.tasks.dv.rtl.functional.scenario import load_scenario
    from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsTask, RTLTestsRequest
    from flexsoc.templates.dv.rtl.functional.support.export import wire_records
    from flexsoc.tasks.signoff.gls.gls import GlsTask, GlsRequest
    from flexsoc.templates.engine import templates

    source, trial = tmp_path / "source", tmp_path / "trial"
    ConfigTask(ConfigRequest("init", source, {"name": "demo"})).run()
    config = source / ".fx/settings.json"
    config.write_text(json.dumps(fixture_settings(profile)))
    seed_fixture(source, profile, "design/model", "dv/model")
    result = ModelTestsTask(ModelTestsRequest(action="run", run_dir=source)).run()
    assert result.status == "PASS", result.detail
    assert len(result.cases) == case_count
    (trial / ".fx").mkdir(parents=True)
    (trial / ".fx/settings.json").write_bytes(config.read_bytes())
    transferred = transfer_verified_vectors(source, trial, case, 1)
    seed_fixture(trial, profile, "design/rtl/csr", "dv/rtl/functional")
    # The DSP fixtures' flat register maps are strict JSON. Exercise the actual
    # encoder template with literal metadata; native RegGen is a separate test.
    csr = trial / "design/rtl/csr"
    banks = sorted(csr.glob("*.hjson"))
    domains = []
    for bank in banks:
        registers = []
        for index, reg in enumerate(json.loads(bank.read_text())["registers"]):
            fields, reset, mask = [], 0, 0
            for field in reg["fields"]:
                msb, lsb = map(int, (field["bits"].split(":") * 2)[:2])
                value = int(field.get("resval", "0"), 0)
                reset |= value << lsb
                mask |= ((1 << (msb - lsb + 1)) - 1) << lsb
                fields.append(dict(name=field["name"], msb=msb, lsb=lsb, reset=value,
                                   swaccess=field.get("swaccess", reg["swaccess"]),
                                   hwaccess=field.get("hwaccess", reg["hwaccess"])))
            registers.append(dict(name=reg["name"], offset=index * 4, reset=reset, mask=mask, fields=fields))
        domains.append(dict(name="main" if profile == "single" else bank.stem.split("_")[-1],
                            registers=registers))
    regmap = csr / "py/demo_regmap.py"
    regmap.parent.mkdir()
    regmap.write_text(templates.render("design/rtl/csr/regmap.py.j2", top="demo", top_repr="'demo'",
        source_names=", ".join(bank.name for bank in banks), primary_domain_repr=repr(domains[0]["name"]),
        readable_repr="('rc','ro','rw','rw0c','rw1c','rw1s')",
        writable_repr="('r0w1c','rw','rw0c','rw1c','rw1s','wo')", domains=domains))
    store = EvidenceStore(trial)
    store.publish("record", "design/rtl/csr/py", {bank.relative_to(trial).as_posix(): bank for bank in banks},
                  {regmap.relative_to(trial).as_posix(): regmap})
    scenarios = trial / "dv/rtl/functional/scenarios"
    prepare_support(scenarios.parent)
    scenario = load_scenario(scenarios, case, seed=1)
    assert scenario.model_vector == transferred
    assert scenario.inputs[source_stream] == wire_records(transferred.data["inputs"][source_stream])
    assert scenario.expected[sink_stream][0].records == wire_records(transferred.data["expected"][sink_stream])
    assert scenario.rtl_parameters == parameters
    # Independent known answers, not simply equality with the artifact reader.
    if profile == "single":
        assert [r["sample"] for r in scenario.inputs[source_stream]] == [16384] + [0] * 9
        assert [r["result"] for r in scenario.expected[sink_stream][0].records] == [8192, 0xf000, 2048] + [0] * 7
    else:
        assert len(scenario.inputs[source_stream]) == 12
        assert scenario.expected[sink_stream][0].records == (
            {"i": -7000 & 0xffff, "q": 5500}, {"i": 1000, "q": 1500},
            {"i": 9000, "q": -2500 & 0xffff})
    with pytest.raises(ValueError, match="missing"):
        load_scenario(scenarios, case, seed=2)
    RTLTestsTask(RTLTestsRequest(action="validate", run_dir=trial)).validate()
    stage = f"dv/rtl/functional/scenario/{case}"
    vector = f"dv/model/results/python/vectors/{case}-1.json"
    assert vector in store.inspect_one(stage).inputs
    assert vector not in store.inspect_one("dv/rtl/functional/scenario/smoke").inputs
    tb = trial / "dv/rtl/functional/interfaces/tlul/tb/cocotb/demo_tb.py"
    tb.parent.mkdir(parents=True)
    tb.write_text("# Authored TB contract\n")
    store.publish("accept", "dv/rtl/tb/tlul/cocotb",
                  {p.relative_to(trial).as_posix(): p for p in (tb, *require_support(scenarios.parent))})
    gls = GlsTask(GlsRequest(action="run", run_dir=trial, interface="tlul", test=case))
    inputs = {}
    gls.prepare({"test": case, "seed": 1}, None, {}, {"parameters": parameters}, inputs, {})
    assert vector in inputs
    # The source Model result remains independent of any trial edits.
    (trial / vector).write_text("{}")
    assert store.inspect_one(stage).freshness == "STALE"
    assert load_verified_vectors(source, case, 1).data == transferred.data
