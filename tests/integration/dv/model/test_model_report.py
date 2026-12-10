"""Generate and inspect HTML using the real public Model Tests lifecycle."""
from tests.support.cli import CLIClient
import json
import subprocess
from pathlib import Path


def invoke(workspace, *arguments):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient(external=True).execute("mtest", "--ws", workspace, "--isolated", *arguments, "--json").require().json()


def payload(path):
    """Decode the inert report data rather than scraping displayed labels."""
    return json.loads(path.read_text().split('id="model-data">', 1)[1].split('</script>', 1)[0])


def test_report_reads_real_execution_and_preserves_its_evidence(tmp_path):
    """Verify native pytest data, stale source, tampered outputs and report ownership."""
    run = tmp_path / "demo"
    model = run / "design/model"
    tests = run / "dv/model"
    model.mkdir(parents=True)
    (tests / "scenarios/components").mkdir(parents=True)
    source = model / "demo_model.py"
    source.write_text('def compute(x):\n    """Double a sample."""\n    return 2*x\n')
    (tests / "scenarios/__init__.py").write_text('"""Test scenarios."""\n')
    (tests / "scenarios/components/__init__.py").write_text('"""Component tests."""\n')
    (tests / "scenarios/components/double.py").write_text('SCENARIO = "double"\n')
    (tests / "demo_model_tests.py").write_text('''"""Verify the model and publish measured numerical vectors."""
import json
import os
from pathlib import Path
from demo_model import compute


def test_double():
    """Run an actual independent known-answer comparison."""
    measured = [compute(x) for x in (1, 2)]
    assert measured == [2, 4]
    folder = Path(os.environ["FLEXSOC_MODEL_ARTIFACTS"]) / "double"
    folder.mkdir()
    (folder / "vectors.csv").write_text("x,y\\n" + "\\n".join(f"{x},{y}" for x,y in zip((1,2),measured)) + "\\n")
    (folder / "metrics.json").write_text(json.dumps({"maximum": max(measured)}))
    (folder / "plots.json").write_text(json.dumps({"schema":1,"case":"double","rows":2,
        "configuration":{},"static_status":"NOT_GENERATED", "plots":[{"kind":"line",
        "scale":"linear","title":"</script><script>bad()</script>","x":"x","x_label":"Input",
        "y_label":"Output","series":[{"column":"y","label":"Measured"}]}]}))
''')
    initial = invoke(run, "--report")
    path = Path(initial["html_report"])
    assert initial["execution_status"] == "NOT_RUN" and not payload(path)["executed"]
    assert not (tests / "results").exists()
    execution = invoke(run, "--run")
    assert execution["status"] == "PASS"
    evidence = run / ".flexsoc/evidence/dv/model/evidence.json"
    original_evidence = evidence.read_bytes()
    original_summary = (tests / "results/summary.json").read_bytes()
    report = invoke(run, "--report")
    assert report["status"] == "GENERATED" and report["execution_status"] == "PASS"
    data = payload(path)
    assert data["datasets"][0]["rows"] == [[1,2],[2,4]]
    assert data["datasets"][0]["metrics"] == {"maximum":4}
    assert '<script>bad()' not in path.read_text()
    assert evidence.read_bytes() == original_evidence
    assert (tests / "results/summary.json").read_bytes() == original_summary
    assert (run / ".flexsoc/evidence/dv/reports/model/evidence.json").is_file()
    source.write_text(source.read_text() + "# edited\n")
    stale = invoke(run, "--report")
    assert stale["freshness"] == "STALE" and payload(path)["executed"]
    assert not next(item for item in payload(path)["sources"] if item["name"].endswith("demo_model.py"))["matches_execution"]
    vector = tests / "results/python/double/vectors.csv"
    vector.write_text("x,y\n1,999\n")
    invalid = invoke(run, "--report")
    assert invalid["execution_status"] == "NOT_VERIFIED"
    assert not payload(path)["datasets"]
    assert evidence.read_bytes() == original_evidence
    assert (tests / "results/summary.json").read_bytes() == original_summary


def test_qualified_snapshot_is_independent_of_report(tmp_path):
    """Use a real Python-only Ethernet L1 flow and verify report generation leaves it qualified."""
    from scripts.run_ip_flow import seed_fixture

    run = tmp_path / "demo"
    seed_fixture(run, "ethernet", "spec", "design/model", "dv/model", name="demo", languages=("python",))
    for stage, args in (("config", ("--init", "--name", "demo", "--version", "1.0.0")),
                        ("config", ("--validate",)), ("spec", ("--validate",)),
                        ("model", ("--validate",)), ("mtest", ("--validate",)),
                        ("mtest", ("--run",)), ("trace", ("--run",)),
                        ("qualify", ("--level", "L1", "--run"))):
        completed = subprocess.run(["fx", stage, "--ws", str(run), "--isolated", *args],
                                   text=True, capture_output=True)
        assert completed.returncode == 0, (stage, completed.stdout, completed.stderr)
    qualification = run / ".flexsoc/qualification/L1/qualification.json"
    original = qualification.read_bytes()
    assert invoke(run, "--report")["execution_status"] == "PASS"
    observed = subprocess.run(["fx", "qualify", "--show", "--ws", str(run), "--isolated", "--json"],
                              check=True, text=True, capture_output=True)
    assert json.loads(observed.stdout)["status"] == "QUALIFIED"
    assert qualification.read_bytes() == original
