"""Author and execute a minimal real L1 design for scoped tests."""
import json

import pytest
from tests.support.cli import CLIClient

def write(run, relative, data):
    """Write a controlled artifact for a policy test, not a simulator result."""
    path = run / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if isinstance(data, dict) else data)
    return path


@pytest.fixture
def common(tmp_path):
    """Produce a tiny real L1 snapshot; component tests may then perturb individual policy inputs."""
    run = tmp_path / "run"
    run.mkdir()
    cli = CLIClient()
    common_args = ("--ws", run, "--isolated")
    cli.execute("config", "--init", "--name", "tiny", "--version", "1.0.0", *common_args).require()
    cli.execute("config", "--validate", *common_args).require()
    write(run, "spec/cds.md", "## CDS-001 — Controlled specification\n")
    write(run, "spec/tds.md", "## TDS-001 — Controlled behavior\nCDS refs: CDS-001\n")
    write(run, "spec/requirements.yaml", "requirements:\n  - id: REQ-001\n    statement: The controlled model shall provide its defined output.\n    spec_refs: [TDS-001]\n")
    write(run, "spec/testplan.yaml", "items:\n  - id: TP1\n    requirements: [REQ-001]\n    qualification_level: L1\n    model_cases: [test_tiny]\n  - id: TP2\n    requirements: [REQ-001]\n    qualification_level: L2\n    tests: [smoke]\n")
    write(run, "design/model/tiny_model.py", "def compute(x): return x + 1\n")
    write(run, "dv/model/tiny_model_tests.py", "from tiny_model import compute\ndef test_tiny(): assert compute(1) == 2\n")
    # Execute the real producer and verify the actual JUnit result; no stored PASS fixture.
    for stage in ("spec", "model", "mtest"):
        cli.execute(stage, "--validate", *common_args).require()
    result = cli.execute("mtest", "--run", "--json", *common_args).require().json()
    assert result["status"] == "PASS" and set(result["cases"].values()) == {"PASS"}
    cli.execute("trace", "--run", "--level", "L1", *common_args).require()
    return run
