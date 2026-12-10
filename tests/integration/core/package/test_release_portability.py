"""Inspect real historical release artifacts in the selected workspace."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import hashlib
import json

import pytest

from flexsoc.interfaces.cli.main import app
from flexsoc.tasks.core.evidence.evidence import EvidenceTask, EvidenceRequest
from flexsoc.tasks.core.package.release import Release
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.graph.graph import Graph
from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.dv.rtl.formal.formal import FormalVerification, FormalRequest

ROOT = TEST_REPOSITORY
UART = ROOT / "hw/ips/uart/1.0.0"


def test_real_loaded_release_source_closure(tmp_path, capsys, monkeypatch):
    """Public load and inspection must use the relocated source, not historical paths."""
    monkeypatch.chdir(ROOT)
    run = tmp_path / "relocated"
    assert app(["package", "--load", str(UART), "--ws", str(run), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "LOADED"
    for bus in ("tlul", "axi_lite", "reg_iface"):
        task = Filelist(run, bus, project_root=ROOT)
        before = task.path.read_bytes()
        assert app(["flist", "--summary", "--itf", bus, "--ws", str(run), "--json"]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["status"] == "CLEAN", result
        assert app(["graph", "--summary", "--itf", bus, "--ws", str(run), "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["status"] == "CLEAN"
        with ExecutionContext().activate() as context:
            graph = Graph(run, bus, project_root=ROOT)
            assert graph.inspect("show").status == "CLEAN"
            assert not context.processes.observed
        assert app(["lint", "--show", "--tool", "slang", "--itf", bus,
                    "--ws", str(run), "--json", "--isolated"]) == 0
        lint = json.loads(capsys.readouterr().out)
        assert lint["action"] == "show" and lint["tools"]
        with task.native_filelist() as native:
            text = native.read_text()
            assert str(run / f"design/rtl/interfaces/{bus}/uart.sv") in text
            assert str(task.source_paths().origin) not in text
        assert task.path.read_bytes() == before
    core = run / "design/rtl/core/uart_core.sv"
    core.write_bytes(core.read_bytes() + b"\n// Changed relocated RTL.\n")
    assert task.inspect().status == "STALE"
    assert graph.inspect().status == "STALE"
    assert task.path.read_bytes() == before


@pytest.fixture(scope="module")
def archived_workspace(tmp_path_factory):
    """Restore the real qualified artifacts once for independent proof-plan inspections."""
    run = tmp_path_factory.mktemp("uart-archived")
    Release(UART).materialize(run)
    return run


@pytest.mark.parametrize("bus", ("tlul", "axi_lite", "reg_iface"))
@pytest.mark.parametrize("mode", ("prove", "cover"))
def test_real_archived_top_proof_plan(bus, mode, archived_workspace):
    """Reconstruct the native job, using actual sealed SBY artifacts, without running a proof."""
    task = FormalVerification(FormalRequest(ROOT, archived_workspace, "summary", bus, target="csr_top", mode=mode))
    path = archived_workspace / f"dv/rtl/formal/results/{bus}/csr_top/{mode}/summary.json"
    record = json.loads(path.read_text())
    entry = EvidenceTask(EvidenceRequest(archived_workspace, "inspect", f"dv/rtl/formal/{bus}/csr_top/{mode}")).run().entries[0]
    assert (entry.state, entry.freshness, entry.integrity) == ("RECORDED", "CLEAN", "VERIFIED")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    roots = task.dependency_paths(bus, record)
    task.verify_proof_plan(record, roots, entry.outputs)
    with pytest.raises(ValueError, match="proof contract changed"):
        task.verify_proof_plan({**record, "top": "wrong"}, roots, entry.outputs)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
