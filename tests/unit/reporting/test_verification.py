"""Keep the shared presentation changes independent of verification Evidence."""
from flexsoc.reporting.verification import model_review, functional_review
from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.templates.engine import templates


def test_model_and_functional_unrun_readers(tmp_path, monkeypatch, capsys):
    """Inspect an actual configured workspace without running tests or writing reports."""
    cli = FlexSoCCLI()
    monkeypatch.setenv("FLEXSOC_WS", str(tmp_path))
    for args in (["config", "--init", "--name", "probe"], ["model", "--setup"], ["mtest", "--setup"]):
        assert cli([*args, "--isolated"]) == 0, capsys.readouterr()
    before = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    model = model_review(tmp_path)
    rtl = functional_review(tmp_path, "tlul")
    assert model["states"]["status"] == "NOT_RUN"
    assert rtl["context"]["interface"] == "tlul"
    assert not (tmp_path / "dv/model/reports").exists()
    assert before == {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}


def test_existing_explorers_use_shared_theme():
    """Both specialist templates retain their own explorers and common theme binding."""
    model = templates.render("dv/model/report/index.html.j2", payload="{}")
    rtl = templates.render("dv/rtl/functional/report/review.js.j2")
    assert "function bindReviewTheme" in model and "function signals" in model
    assert "function bindReviewTheme" in rtl and "case-search" in rtl


def test_vector_matrix_requires_exact_execution_closure(tmp_path, monkeypatch):
    """Use sealed controlled records, not equal case names, to establish replay."""
    import json
    from types import SimpleNamespace
    from flexsoc.reporting.verification import vector_review
    from flexsoc.tasks.core.evidence.store import EvidenceStore
    from flexsoc.tasks.dv.vectors import load_verified_vectors
    from flexsoc.api.dv.rtl.functional.api import RTLTestsAPI
    from flexsoc.tasks.signoff.signoff import SignoffTask
    from tests.unit.dv.test_portable_vectors import producer

    workspace = tmp_path / "ws"
    src, _, vector_path = producer(workspace)
    vector = load_verified_vectors(workspace, "impulse", 1)
    store = EvidenceStore(workspace)
    closure = {p.relative_to(workspace).as_posix(): p for p in vector.dependencies}
    rtl_stage = "dv/rtl/functional/execution/tlul/impulse"
    syn_stage = "signoff/post_syn/tlul/gls/impulse/execution"
    impl_stage = "signoff/post_impl/tlul/gls/impulse/execution"

    def publish(stage, inputs):
        path = workspace / stage / "controlled.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"status": "PASS"}))
        store.publish("record", stage, inputs, {path.relative_to(workspace).as_posix(): path})

    # Control only the public readers; real evidence hashes and comparison run.
    monkeypatch.setattr(RTLTestsAPI, "execute", lambda self, request: SimpleNamespace(
        status="PASS", freshness="CLEAN", integrity="VERIFIED", metrics={"seed": 1}))
    monkeypatch.setattr(SignoffTask, "__init__", lambda self, request: None)
    monkeypatch.setattr(SignoffTask, "inspect_stage", lambda self, stage: SimpleNamespace(
        status="PASS", freshness="CLEAN", integrity="VERIFIED", details={"seed": 2 if "post_impl" in stage else 1}))
    publish(rtl_stage, closure)
    publish(syn_stage, {src.relative_to(workspace).as_posix(): src})
    publish(impl_stage, closure)
    before = {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob("*") if p.is_file()}
    row, = vector_review(workspace, tmp_path, "tlul")["sections"][0]["rows"]
    assert row["model"] == "PASS (verified export)"
    assert row["rtl"] == "PASS (verified replay)"
    assert row["gls_syn"] == row["gls_impl"] == "PASS (not bound to this vector)"
    assert before == {p.relative_to(workspace): p.read_bytes() for p in workspace.rglob("*") if p.is_file()}
    publish(syn_stage, closure)
    row, = vector_review(workspace, tmp_path, "tlul")["sections"][0]["rows"]
    assert row["gls_syn"] == "PASS (verified replay)"
    vector_path.write_text("{}")
    row, = vector_review(workspace, tmp_path, "tlul")["sections"][0]["rows"]
    assert row["model"].startswith("UNAVAILABLE") and row["rtl"] == "—"
