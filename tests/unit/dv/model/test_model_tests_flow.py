"""Exercise Model Tests through the CLI with real native test tools."""
from tests.support.cli import CLIClient
from scripts.run_ip_flow import seed_fixture
import json
import shutil

import pytest


def invoke(stage, *args, expected=0):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(stage, *args).require(expected).stdout


@pytest.mark.parametrize("profile,expected", (("single", 6), ("multi", 5)))
def test_model_tests_python_full_lifecycle(tmp_path, profile, expected):
    """Setup, edit, accept and execute actual pytest tests with native JUnit."""
    run = tmp_path / "uart"
    seed_fixture(run, profile, "design/model", "dv/model", name="uart", languages=("python",))
    invoke("model", "--ws", run, "--validate")
    invoke("mtest", "--ws", run, "--validate")
    invoke("model", "--ws", run, "--setup")
    invoke("mtest", "--ws", run, "--setup")
    tests = run / "dv/model/uart_model_tests.py"
    tests.write_text(tests.read_text() + "\n# Authored model test change\n")
    before = json.loads(invoke("mtest", "--ws", run, "--summary", "--json"))
    assert before["freshness"] == "STALE"
    invoke("mtest", "--ws", run, "--setup")
    assert "# Authored model test change" in tests.read_text()
    invoke("mtest", "--ws", run, "--validate")
    assert json.loads(invoke("mtest", "--ws", run, "--summary", "--json"))["freshness"] == "CLEAN"
    invoke("mtest", "--ws", run, "--run")
    reported = json.loads(invoke("mtest", "--ws", run, "--show", "--json"))
    assert reported["status"] == "PASS" and len(reported["cases"]) == expected
    assert set(reported["cases"].values()) == {"PASS"}
    result_dir = run / "dv/model/results"
    assert {p.name for p in result_dir.iterdir()} == {"summary.json", "python"}
    assert (result_dir / "python/junit.xml").is_file()
    assert not (result_dir / "attempts").exists()
    record = run / ".fx/evidence/dv/model/evidence.json"
    snapshot = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                for p in (record, result_dir / "summary.json", result_dir / "python/junit.xml")}
    invoke("mtest", "--ws", run, "--show")
    invoke("mtest", "--ws", run, "--summary")
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in snapshot} == snapshot
    invoke("mtest", "--ws", run, "--setup", "--force")
    assert "# Authored model test change" not in tests.read_text()


@pytest.mark.skipif(not shutil.which("gcc"), reason="GCC not available")
def test_model_tests_mixed_python_c_and_latest_run(tmp_path):
    """Run actual mixed native test groups with one result folder per language."""
    run = tmp_path / "uart"
    seed_fixture(run, "single", "design/model", "dv/model", name="uart", languages=("python", "c"))
    invoke("model", "--ws", run, "--validate")
    invoke("mtest", "--ws", run, "--validate")
    for lang in ("python", "c"):
        invoke("model", "--ws", run, "--setup", "--lang", lang)
        invoke("mtest", "--ws", run, "--setup", "--lang", lang)
    invoke("mtest", "--ws", run, "--run")
    data = json.loads(invoke("mtest", "--ws", run, "--show", "--json"))
    assert data["status"] == "PASS" and set(data["runners"]) == {"python", "c"}
    assert set(data["cases"]) == {f"python:{name}" for name in ("blind_acquisition", "cross_language", "frequency_response", "impulse_response", "low_signal", "saturation")} | {"c:impulse_response", "c:cross_language"}
    output = run / "dv/model/results"
    assert {p.name for p in output.iterdir()} == {"summary.json", "python", "c"}
    (run / "dv/model/uart_model_tests.c").unlink()
    (run / "dv/model/scenarios.h").unlink()
    invoke("mtest", "--ws", run, "--run")
    assert {p.name for p in output.iterdir()} == {"summary.json", "python"}
    assert json.loads((output / "summary.json").read_text())["runners"] == {"python": 0}


def test_failed_python_runner_persists_failed_report(tmp_path):
    """A runner failure remains visible and cannot be mistaken for PASS."""
    run = tmp_path / "uart"
    invoke("model", "--ws", run, "--setup")
    invoke("mtest", "--ws", run, "--setup")
    test = run / "dv/model/uart_model_tests.py"
    test.write_text("def test_failure():\n    assert False\n")
    invoke("mtest", "--ws", run, "--run", expected=2)
    result = json.loads(invoke("mtest", "--ws", run, "--show", "--json"))
    assert result["status"] == "FAILED"
    assert result["cases"] == {"test_failure": "FAILED"}
    assert (run / "dv/model/results/python/stderr.log").is_file()
    assert result["integrity"] == "VERIFIED"


def test_mtest_can_run_without_prior_accepted_evidence(tmp_path):
    """Technical test execution must not depend on accepted Model or test baselines."""
    run = tmp_path / "uart"
    seed_fixture(run, "single", "design/model", "dv/model", name="uart", languages=("python",))
    invoke("model", "--ws", run, "--setup")
    invoke("mtest", "--ws", run, "--setup")
    assert not (run / ".fx/evidence/design/model/evidence.json").exists()
    assert not (run / ".fx/evidence/dv/model/accepted/evidence.json").exists()
    invoke("mtest", "--ws", run, "--run")
    data = json.loads(invoke("mtest", "--ws", run, "--show", "--json"))
    assert data["status"] == "PASS" and len(data["cases"]) == 6
    assert not (run / ".fx/evidence/design/model/evidence.json").exists()


@pytest.mark.skipif(not shutil.which("octave"), reason="GNU Octave not installed")
@pytest.mark.parametrize("profile", ("single", "multi"))
def test_real_octave_scaffold_runner(tmp_path, profile):
    """Execute authored Octave scenarios with the native GNU Octave binary."""
    run = tmp_path / profile / "uart"
    seed_fixture(run, profile, "design/model", "dv/model", name="uart", languages=("octave",))
    invoke("model", "--ws", run, "--validate")
    invoke("mtest", "--ws", run, "--validate")
    invoke("model", "--ws", run, "--setup", "--lang", "octave")
    invoke("mtest", "--ws", run, "--setup", "--lang", "octave")
    invoke("mtest", "--ws", run, "--run")
    result = json.loads(invoke("mtest", "--ws", run, "--show", "--json"))
    assert result["status"] == "PASS" and result["runners"] == {"octave": 0}
    assert result["cases"] and set(result["cases"].values()) == {"PASS"}
    output = run / "dv/model/results"
    assert {path.name for path in output.iterdir()} == {"summary.json", "octave"}
    assert (output / "octave/stdout.log").is_file()


@pytest.mark.parametrize("language,profile,expected", (
    ("python", "single", 6), ("python", "multi", 5),
    ("c", "single", 2), ("c", "multi", 2),
    ("octave", "single", 2), ("octave", "multi", 2),
))
def test_scaffold_cases_are_not_run_and_sources_are_visible(tmp_path, language, profile, expected):
    """Read authored scenario IDs without executing a runner or changing Evidence."""
    run = tmp_path / "demo"
    seed_fixture(run, profile, "design/model", "dv/model", name="demo", languages=(language,))
    invoke("model", "--ws", run, "--validate")
    invoke("mtest", "--ws", run, "--validate")
    invoke("model", "--ws", run, "--setup", "--lang", language)
    invoke("mtest", "--ws", run, "--setup", "--lang", language)
    result = json.loads(invoke("mtest", "--ws", run, "--summary", "--json"))
    assert result["status"] == "NOT_RUN"
    assert len(result["cases"]) == expected
    assert set(result["cases"].values()) == {"NOT_RUN"}
    assert result["sources"] and result["model_sources"]
    assert all(run.as_posix() in source for source in (*result["sources"], *result["model_sources"]))
    summary = invoke("mtest", "--ws", run, "--summary")
    assert "NOT_RUN" in summary and "Test sources" in summary
    assert "dv/model/" not in summary
    assert "dv/model/" in invoke("mtest", "--ws", run, "--show")
    model_summary = invoke("model", "--ws", run, "--summary")
    assert "Sources" in model_summary and "design/model/" not in model_summary
    assert "design/model/" in invoke("model", "--ws", run, "--show")
    assert not (run / "dv/model/results/summary.json").exists()


def test_authored_python_expected_value_failure_is_reported(tmp_path):
    """Changing an independent known answer must produce a real failed runner."""
    run = tmp_path / "demo"
    seed_fixture(run, "single", "design/model", "dv/model", name="demo", languages=("python",))
    invoke("model", "--ws", run, "--validate")
    invoke("mtest", "--ws", run, "--validate")
    invoke("model", "--ws", run, "--setup")
    invoke("mtest", "--ws", run, "--setup")
    scenarios = run / "dv/model/scenarios/components/impulse_response.py"
    original = scenarios.read_text(encoding="utf-8")
    assert "[8192, -4096, 2048, *([0] * 7)]" in original
    scenarios.write_text(original.replace("[8192, -4096, 2048, *([0] * 7)]", "[8193, -4096, 2048, *([0] * 7)]", 1), encoding="utf-8")
    invoke("mtest", "--ws", run, "--validate")
    invoke("mtest", "--ws", run, "--run", expected=2)
    result = json.loads(invoke("mtest", "--ws", run, "--show", "--json"))
    assert result["status"] == "FAILED"
    assert result["cases"]["impulse_response"] == "FAILED"
    assert result["cases"]["saturation"] == "PASS"


def test_generic_model_scaffold_does_not_pass(tmp_path):
    """An untouched generic model/test pair fails the actual native pytest runner."""
    run = tmp_path / "widget"
    invoke("model", "--ws", run, "--setup")
    invoke("mtest", "--ws", run, "--setup")
    invoke("mtest", "--ws", run, "--run", expected=2)
    summary = json.loads((run / "dv/model/results/summary.json").read_text())
    assert summary["status"] == "FAILED" and summary["cases"] == {"functional": "FAILED"}
    assert "Define model inputs" in (run / "dv/model/results/python/stdout.log").read_text()
