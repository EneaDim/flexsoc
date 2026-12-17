"""Run independent crossing stages through the real public executable."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
from flexsoc.tasks.dv.rtl.crossing.encoding import unpack_document
from pathlib import Path
import shutil
import pytest
from scripts.run_ip_flow import IPFlowRunner, seed_fixture


@pytest.mark.e2e
@pytest.mark.eda
@pytest.mark.parametrize("profile", ("single", "multi", "ethernet"))
def test_structural_workflow(tmp_path, profile):
    """Consume actual Graph output for all three interfaces without rewriting it."""
    missing = [tool for tool in ("fx", "slang") if not shutil.which(tool)]
    missing += [name for name in ("hjson", "mako", "mistletoe") if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("real structural prerequisites missing: " + ", ".join(missing))
    root = TEST_REPOSITORY
    if not (root / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen unavailable")
    run = tmp_path / profile
    runner = IPFlowRunner()
    runner.configure(run, profile, period_ns=10.0)
    seed_fixture(run, profile, "design/rtl/csr", "design/rtl/core")
    for args in (("csr", "--validate"), ("csr", "--rtl"), ("rtl", "--validate")):
        runner.run_cli(run, *args)
    reports = {}
    core_crossings = {}
    for interface in ("reg_iface", "tlul", "axi_lite"):
        for args in (("rtl", "--top"), ("flist", "--run"), ("graph", "--run"),
                     ("graph", "--validate"), ("sdc", "--run"), ("sdc", "--validate"),
                     ("lint", "--run", "--tool", "slang"), ("lint", "--validate", "--tool", "slang")):
            runner.run_cli(run, *args, "--itf", interface)
        lint = runner.run_cli(run, "lint", "--summary", "--tool", "slang", "--itf", interface,
                       "--json", capture=True)
        tools = json.loads(lint.stdout)["tools"]
        assert len(tools) == 1 and tools[0]["interface"] == interface
        assert tools[0]["tool"] == "slang" and tools[0]["status"] == "PASS"
        runner.run_cli(run, "lint", "--summary", "--tool", "slang", "--itf", interface)
        graph = run / "design/rtl/interfaces" / interface / "graph"
        before = {path: (path.read_bytes(), path.stat().st_mtime_ns)
                  for path in graph.iterdir() if path.is_file()}
        for scope in ("cdc", "rdc"):
            result = runner.run_cli(run, scope, "--run", "--itf", interface, "--json", check=False, capture=True)
            observed = unpack_document(json.loads(result.stdout))
            # A real violation is not an infrastructure failure.
            assert observed["technical_status"] in {"PASS", "REVIEW", "FAIL"}
            assert result.returncode == (1 if observed["technical_status"] == "FAIL" else 0)
            assert len(observed["details"]["checks"]) == (17 if scope == "cdc" else 18)
            assert observed["freshness"] == "CLEAN" and observed["integrity"] == "VERIFIED"
            assert observed["details"]["sequential_elements"] > 0
            assessments = observed["details"]["assessment_counts"]
            assert set(assessments) == {"PASS", "FAIL", "REVIEW"}
            assert sum(assessments.values()) == observed["details"]["crossing_count"]
            assert sum(observed["details"]["review_counts"].values()) == assessments["REVIEW"]
            assert sum(observed["details"]["obligation_counts"].values()) == observed["details"]["crossing_count"]
            assert all("observation_status" in check for check in observed["details"]["checks"])
            findings = [item for check in observed["details"]["checks"] for item in check["findings"]]
            traced = [item for item in findings if "crossing_id" in item]
            identifiers = {item["crossing_id"] for item in traced}
            assert len(identifiers) == len(traced) == observed["details"]["crossing_count"]
            assert all("rtl_trace" in item for item in findings)
            assert len({item["finding_id"] for item in findings}) == len(findings)
            if findings:
                runner.run_cli(run, scope, "--debug", findings[0]["finding_id"], "--itf", interface)
            assert all(set(item.get("crossing_ids", ())) <= identifiers for item in findings)
            for item in traced:
                assert item["assessment_coverage"] == "OBSERVED_PATH_ONLY"
                assert item["obligation_status"] in {"OPEN", "CORRECTION_REQUIRED"}
                trace = item["rtl_trace"]
                assert trace["kind"] == "OBSERVED_DEPENDENCY_WITNESS"
                assert trace["path"][0] == item["source"]["name"]
                assert trace["path"][-1] == item["destination"]["name"]
                assert any(ref["role"] == "register_assignment" for ref in trace["locations"])
                assert all(ref["line"] > 0 and (ref["end_line"] is None or ref["end_line"] >= ref["line"])
                           for ref in trace["locations"])
            for key in ("summary", "report"):
                path = Path(observed[key])
                reports[path] = path.read_bytes()
            # Compare core-to-core crossings separately from wrapper logic.
            # Slang symbol addresses are elaboration-local, so use hierarchy
            # and normalized domains, not raw AST IDs or total finding counts.
            core = observed["top"] + ".u_core."
            rule_ids = {"CDC-004"} if scope == "cdc" else {"RDC-009", "RDC-010"}
            signature = {(f["source"]["name"], f["destination"]["name"],
                          tuple(f["source_domain"]), tuple(f["destination_domain"]),
                          check["id"], f.get("protection", ""), f["assessment"])
                         for check in observed["details"]["checks"] if check["id"] in rule_ids
                         for f in check["findings"]
                         if f["source"]["name"].startswith(core) and f["destination"]["name"].startswith(core)}
            core_crossings[(interface, scope)] = signature
            runner.run_cli(run, scope, "--validate", "--itf", interface)
            runner.run_cli(run, scope, "--summary", "--itf", interface)
            review_view = runner.run_cli(run, scope, "--summary", "--itf", interface, "--json", capture=True)
            closure = json.loads(review_view.stdout)["review"]
            assert closure["ledger_state"] == "MISSING"
            assert set(closure["dimensions"]) == {"assessment", "obligations", "coverage"}
            assert not Path(closure["path"]).exists()
            assert all(target["status"] != "PASS_REVIEWED" for target in closure["targets"])
            # Verify human details without flooding the workflow terminal.
            # Full persistent reports remain available in the workspace.
            shown = runner.run_cli(run, scope, "--show", "--itf", interface, capture=True)
            assert "Report:" in shown.stdout
            selected = runner.run_cli(run, scope, "--debug", min(rule_ids), "--itf", interface, capture=True)
            assert min(rule_ids) in selected.stdout and "Report:" in selected.stdout
            if traced:
                identifier = traced[0]["crossing_id"]
                selected = runner.run_cli(run, scope, "--debug", identifier, "--itf", interface, capture=True)
                assert identifier in selected.stdout and "Observed dependency:" in selected.stdout
                assert "RTL " in selected.stdout and "Report:" in selected.stdout
                assert "Source RTL" in selected.stdout and "Destination RTL" in selected.stdout
        assert {path: (path.read_bytes(), path.stat().st_mtime_ns)
                for path in graph.iterdir() if path.is_file()} == before
    assert all(path.read_bytes() == value for path, value in reports.items())
    for scope in ("cdc", "rdc"):
        reference = core_crossings[("reg_iface", scope)]
        for interface in ("tlul", "axi_lite"):
            observed = core_crossings[(interface, scope)]
            assert observed == reference, (scope, interface, "core crossing mismatch",
                                           sorted(reference - observed), sorted(observed - reference))
