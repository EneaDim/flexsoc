"""Portable vectors are numerical data, never an unverified PASS claim."""
import copy
import json

import pytest

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.dv.rtl.functional.scenario import load_verified_vectors
from flexsoc.templates.dv.rtl.functional.support.export import validate_vectors, wire_records
from flexsoc.tasks.dv.model.tests import write_vectors


def payload():
    """Use the signed extremes and a two-field interface."""
    return {"schema": 1, "case": "impulse", "seed": 1,
            "configuration": {"adapt": False, "taps": [1, -2]},
            "inputs": {"samples": {"fields": {"sample": {"width": 16, "signed": True},
                                               "valid": {"width": 1, "signed": False}},
                                   "records": [{"sample": -32768, "valid": 1}]}},
            "expected": {"results": {"fields": {"result": {"width": 16, "signed": True}},
                                     "records": [{"result": -1}, {"result": 32767}]}}}


def producer(run, *, status="PASS", case_status="PASS", recorded=True, mixed=False):
    """Seal actual files using the same store as ModelTestsTask."""
    src = run / "design/model/demo.py"
    src.parent.mkdir(parents=True)
    src.write_text("# Model source\n")
    root = run / "dv/model/results"
    vector = write_vectors(root / "python", payload())
    summary = root / "summary.json"
    summary.write_text(json.dumps({"schema": 1, "status": status,
                                   "cases": {"python:impulse" if mixed else "impulse": case_status},
                                   "runners": {"python": 0, **({"c": 0} if mixed else {})}}))
    if recorded:
        EvidenceStore(run).publish("record", "dv/model", {src.relative_to(run).as_posix(): src},
                                  {p.relative_to(run).as_posix(): p for p in (summary, vector)})
    return src, summary, vector


@pytest.mark.parametrize("mixed", [False, True])
def test_verified_export_round_trip(tmp_path, mixed):
    src, summary, vector = producer(tmp_path, mixed=mixed)
    data, dependencies = load_verified_vectors(tmp_path, "impulse", 1)
    assert data == payload()
    assert {src, summary, vector} <= set(dependencies)
    assert len(dependencies) == 5
    assert wire_records(data["inputs"]["samples"]) == ({"sample": 32768, "valid": 1},)
    assert wire_records(data["expected"]["results"]) == ({"result": 65535}, {"result": 32767})


@pytest.mark.parametrize("key,value", [("schema", True), ("seed", -1), ("case", "../test"),
                                        ("configuration", {"x": 1.5}), ("inputs", {}), ("expected", {})])
def test_invalid_identity_and_schema(key, value):
    data = payload()
    data[key] = value
    with pytest.raises(ValueError):
        validate_vectors(data)


@pytest.mark.parametrize("value", [-32769, 32768, True, 1.0, "1"])
def test_reject_out_of_range_or_non_integer(value):
    data = payload()
    data["inputs"]["samples"]["records"][0]["sample"] = value
    with pytest.raises(ValueError, match="out of range"):
        validate_vectors(data)


@pytest.mark.parametrize("kind", ["source", "vector", "summary", "seal", "new_source"])
def test_stale_or_corrupt_provenance_rejected(tmp_path, kind):
    src, summary, vector = producer(tmp_path)
    if kind == "new_source":
        (src.parent / "new.py").write_text("# New model source\n")
    else:
        path = {"source": src, "vector": vector, "summary": summary,
                "seal": EvidenceStore(tmp_path).stage_path("dv/model").with_suffix(".sha256")}[kind]
        path.write_text("0" * 64 if kind == "seal" else path.read_text() + "\n")
    with pytest.raises(ValueError, match="current verified"):
        load_verified_vectors(tmp_path, "impulse", 1)


@pytest.mark.parametrize("status,case_status,recorded", [("FAILED", "PASS", True), ("PASS", "FAILED", True),
                                                         ("PASS", "PASS", False), ("NOT_RUN", "PASS", True)])
def test_unverified_or_failed_case_is_not_replayable(tmp_path, status, case_status, recorded):
    producer(tmp_path, status=status, case_status=case_status, recorded=recorded)
    with pytest.raises(ValueError):
        load_verified_vectors(tmp_path, "impulse", 1)


def test_duplicate_and_wrong_seed(tmp_path):
    _, _, vector = producer(tmp_path)
    with pytest.raises(FileExistsError):
        write_vectors(vector.parent.parent, payload())
    with pytest.raises(ValueError, match="missing"):
        load_verified_vectors(tmp_path, "impulse", 2)


def test_reject_bad_stream_fields():
    data = copy.deepcopy(payload())
    del data["inputs"]["samples"]["records"][0]["valid"]
    with pytest.raises(ValueError, match="fields disagree"):
        validate_vectors(data)


def test_model_replay_matches_explicit_scenario(tmp_path):
    """The existing Scenario contract must not accept changed transfers or seed."""
    from flexsoc.tasks.dv.rtl.functional.scenario import Scenario, StreamExpectation

    producer(tmp_path)
    vector = load_verified_vectors(tmp_path, "impulse", 1)

    async def sequence(ctx):
        await ctx.send("samples")
        await ctx.wait_checked("results")

    case = Scenario("impulse", sequence, seed=1, model_config={"adapt": False}, model_vector=vector,
                    inputs={"samples": wire_records(vector.data["inputs"]["samples"])},
                    expected={"results": (StreamExpectation(wire_records(vector.data["expected"]["results"])),)})
    case.validate()
    assert case.vector_dependencies == vector.dependencies
    case.seed = 2
    with pytest.raises(ValueError, match="identity"):
        case.validate()
    case.seed = 1
    case.model_config = {"adapt": True}
    with pytest.raises(ValueError, match="configuration"):
        case.validate()
    case.model_config = {"adapt": False}
    original_inputs = case.inputs
    case.inputs = {"samples": ({"sample": 1, "valid": 1},)}
    with pytest.raises(ValueError, match="inputs disagree"):
        case.validate()
    case.inputs = original_inputs
    case.expected = {"results": (StreamExpectation(({"result": 0},)),)}
    with pytest.raises(ValueError, match="expectations"):
        case.validate()


def test_opt_in_replay_acceptance_tracks_model_closure(tmp_path):
    """Exercise the actual authored RTL acceptance and native GLS preparation."""
    from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsRequest, RTLTestsTask
    from flexsoc.tasks.signoff.gls.gls import GlsRequest, GlsTask
    from tests.support.cli import CLIClient

    CLIClient().execute("config", "--init", "--ws", tmp_path, "--name", "demo").require(0)
    config = tmp_path / ".fx/settings.json"
    data = json.loads(config.read_text())
    data["verification_interfaces"] = {
        "samples": {"direction": "input", "clock": "clk_i", "valid": "in_valid",
                    "fields": {"sample": "x", "valid": "v"}},
        "results": {"direction": "output", "clock": "clk_i", "valid": "out_valid",
                    "fields": {"result": "y"}},
    }
    config.write_text(json.dumps(data))
    _, _, vector_path = producer(tmp_path)
    folder = tmp_path / "dv/rtl/functional/scenarios"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text("")
    (folder / "impulse.py").write_text('''from pathlib import Path
from flexsoc.tasks.dv.rtl.functional.scenario import load_verified_vectors
from flexsoc.templates.dv.rtl.functional.support.export import wire_records
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation

async def sequence(ctx):
    await ctx.send("samples")
    await ctx.wait_checked("results")

def build(seed=1):
    vector = load_verified_vectors(Path(__file__).resolve().parents[4], "impulse", seed)
    return Scenario("impulse", sequence, seed=seed, model_config={"adapt": False},
        model_vector=vector, inputs={"samples": wire_records(vector.data["inputs"]["samples"])},
        expected={"results": (StreamExpectation(wire_records(vector.data["expected"]["results"])),)})
''')
    (folder / "legacy.py").write_text('''from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation
async def sequence(ctx): pass
def build(seed=1):
    return Scenario("legacy", sequence, seed=seed, inputs={"samples": ({"sample": 1, "valid": 1},)},
        expected={"results": (StreamExpectation(({"result": 1},)),)})
''')
    task = RTLTestsTask(RTLTestsRequest(action="validate", run_dir=tmp_path))
    task.validate()
    store = EvidenceStore(tmp_path)
    stage = "dv/rtl/functional/scenario/impulse"
    accepted = store.inspect_one(stage)
    legacy = store.inspect_one("dv/rtl/functional/scenario/legacy")
    assert accepted.freshness == legacy.freshness == "CLEAN"
    key = vector_path.relative_to(tmp_path).as_posix()
    assert key in accepted.inputs and key not in legacy.inputs
    # GLS uses the same accepted Scenario and includes the exact vector closure.
    tb = tmp_path / "dv/rtl/functional/interfaces/tlul/tb/cocotb/demo_tb.py"
    tb.parent.mkdir(parents=True)
    tb.write_text("# Authored TB\n")
    store.publish("accept", "dv/rtl/tb/tlul/cocotb", {tb.relative_to(tmp_path).as_posix(): tb})
    gls = GlsTask(GlsRequest(action="run", run_dir=tmp_path, interface="tlul", test="impulse"))
    inputs, external = {}, {}
    gls.prepare({"test": "impulse", "seed": 1}, None, {}, {"parameters": {}}, inputs, external)
    assert key in inputs
    assert any(path.endswith("/dv/rtl/functional/scenario.py") for path in external)
    assert any(path.endswith("/support/export.py") for path in external)
    # New Model Test files invalidate only the replay, not an unrelated legacy case.
    authored_test = tmp_path / "dv/model/another_test.py"
    authored_test.write_text("# newly authored Model Test\n")
    assert store.inspect_one(stage).freshness == "STALE"
    assert store.inspect_one("dv/rtl/functional/scenario/legacy").freshness == "CLEAN"
    with pytest.raises(ValueError, match="current verified"):
        load_verified_vectors(tmp_path, "impulse", 1)



def test_local_replay_requires_no_backend_but_framework_checks_seal(tmp_path):
    """Use the generated local reader and keep provenance enforcement in the backend."""
    import subprocess
    import sys
    from flexsoc.tasks.dv.rtl.functional.support_files import prepare_support
    from flexsoc.tasks.dv.rtl.functional.scenario import load_scenario

    source, _, vector_path = producer(tmp_path)
    folder = tmp_path / "dv/rtl/functional/scenarios"
    folder.mkdir(parents=True)
    (folder / "__init__.py").touch()
    prepare_support(folder.parent)
    (folder / "impulse.py").write_text('''from pathlib import Path
from support import Scenario, StreamExpectation
from support.export import read_vectors, wire_records

async def sequence(ctx):
    await ctx.send("samples")
    await ctx.wait_checked("results")

def build(seed=1):
    vector = read_vectors(Path(__file__).resolve().parents[4], "impulse", seed)
    return Scenario("impulse", sequence, seed=seed, model_config={"adapt": False},
        model_vector=vector, inputs={"samples": wire_records(vector.data["inputs"]["samples"])},
        expected={"results": (StreamExpectation.from_vector(vector.data["expected"]["results"]),)})
''')
    script = '''import importlib.util
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
assert importlib.util.find_spec("flexsoc") is None
from support.scenario import load_scenario
case = load_scenario(Path(sys.argv[1]) / "scenarios", "impulse")
assert case.inputs["samples"] == ({"sample": 32768, "valid": 1},)
assert case.expected["results"][0].records == ({"result": 65535}, {"result": 32767})
assert len(case.vector_dependencies) == 1
assert not any(key == "flexsoc" or key.startswith("flexsoc.") for key in sys.modules)
'''
    subprocess.run([sys.executable, "-I", "-S", "-c", script, str(folder.parent)], check=True)
    scenario = load_scenario(folder, "impulse")
    assert {source, vector_path} <= set(scenario.vector_dependencies)
    source.write_text(source.read_text() + "\n# Change after Model execution\n")
    subprocess.run([sys.executable, "-I", "-S", "-c", script, str(folder.parent)], check=True)
    with pytest.raises(ValueError, match="current verified"):
        load_scenario(folder, "impulse")
