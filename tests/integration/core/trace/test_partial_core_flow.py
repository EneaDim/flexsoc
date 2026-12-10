"""Exercise core invariants with real model execution and public commands."""
import json

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.executors.process import snapshot_files
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.package.release import Release
from scripts.run_ip_flow import seed_fixture
import pytest


def test_partial_trace_and_transitive_freshness(tmp_path, monkeypatch, capsys):
    """Missing stages are observations; an obsolete model cannot prove coverage."""
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()

    def invoke(*args, expected=0):
        """Execute a real CLI operation and decode its JSON result."""
        code = cli(list(args) + ["--json"])
        captured = capsys.readouterr()
        assert code == expected, (args, captured.out, captured.err)
        return json.loads(captured.out)

    invoke("config", "--init", "--name", "demo", "--version", "1.0.0")
    invoke("config", "--validate")
    before = snapshot_files(run)
    assert invoke("trace", "--show")["status"] == "NOT_RUN"
    assert invoke("qualify", "--show")["status"] == "NOT_RUN"
    assert snapshot_files(run) == before
    result = invoke("trace", "--run", "--level", "L2", "--itf", "tlul")
    assert result["issues"] and result["rtl_covered"] == 0
    assert not (run / ".flexsoc/trace/summary.json").exists()
    seed_fixture(run, "single", "spec", "design/model", "dv/model")
    for stage in ("spec", "model", "mtest"):
        invoke(stage, "--validate")
    invoke("mtest", "--run")
    assert invoke("trace", "--run")["model_covered"] > 0
    assert invoke("qualify", "--run")["status"] == "QUALIFIED"
    (run / "spec/engineering-notes.txt").write_text("Unaccepted scratch notes\n")
    assert invoke("qualify", "--show")["status"] == "STALE"
    assert invoke("trace", "--show")["freshness"] == "STALE"
    # Spec now includes every visible document, not only canonical names.
    (run / "spec/engineering-notes.txt").unlink()
    assert invoke("qualify", "--show")["status"] == "QUALIFIED"
    library = tmp_path / "library"
    invoke("package", "--save", "--library", str(library))
    release = library / "demo/1.0.0"
    Release(release)
    assert not (release / "spec/engineering-notes.txt").exists()
    unexpected = release / "unlisted.txt"
    unexpected.write_text("untracked bytes\n")
    with pytest.raises(ValueError, match="unlisted"):
        Release(release)
    unexpected.unlink()
    manifest = release / ".flexsoc/manifest.json"
    original = manifest.read_text()
    manifest.write_text('{"schema":2,' + original.lstrip()[1:])
    with pytest.raises(ValueError, match="duplicate"):
        Release(release)
    manifest.write_text(original)
    Release(release)

    # A new source was not in the old digest inventory. It must still
    # invalidate the execution and the observed trace without a producer run.
    helper = run / "design/model/new_helper.py"
    helper.write_text("VALUE = 1\n")
    assert invoke("trace", "--show")["freshness"] == "STALE"
    assert invoke("qualify", "--show")["status"] == "STALE"
    helper.unlink()
    model = run / "design/model/demo_model.py"
    original = model.read_text()
    model.write_text(original + "\n# Changed model revision\n")
    evidence = EvidenceStore(run)
    assert evidence.inspect_one("dv/model").freshness == "STALE"
    assert evidence.inspect_one("trace").freshness == "STALE"
    before = snapshot_files(run)
    stale = invoke("trace", "--show")
    assert stale["freshness"] == "STALE" and stale["model_covered"] == 0
    assert invoke("qualify", "--show")["status"] == "STALE"
    assert snapshot_files(run) == before
    result = invoke("trace", "--run")
    assert result["model_covered"] == 0 and result["issues"]
    model.write_text(original)
    assert invoke("trace", "--show")["freshness"] == "STALE"
    assert invoke("trace", "--run")["model_covered"] > 0

    # Removing a concept document must not hide independent RTL/model links.
    (run / "spec/cds.md").unlink()
    result = invoke("trace", "--run")
    assert any("cds.md" in issue for issue in result["issues"])
    details = invoke("trace", "--show")
    assert details["rows"] and all(not row["cds"] for row in details["rows"])
    assert any(row["tds"] for row in details["rows"])
    l2 = invoke("trace", "--run", "--level", "L2", "--itf", "tlul")
    assert l2["issues"] and l2["rtl_required"] > 0
    # Mandatory qualification gates are not weakened by partial Trace.
    denied = invoke("qualify", "--run", expected=1)
    assert denied["status"] == "FAILED" and denied["issues"]
    assert not (run / ".flexsoc/qualification/L1/qualification.sha256").exists()
