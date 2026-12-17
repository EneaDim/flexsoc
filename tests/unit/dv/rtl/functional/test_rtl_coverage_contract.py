"""Coverage requires current measured and accepted execution evidence."""
from tests.support.cli import CLIClient

from flexsoc.tasks.dv.rtl.functional.coverage import Coverage


def test_coverage_refuses_unrecorded_database(tmp_path):
    """An arbitrary native-looking file is not a measured, sealed execution."""
    from flexsoc.tasks.dv.rtl.functional.coverage import CoverageRequest

    run = tmp_path / "run"
    cli = CLIClient()
    cli.execute("config", "--init", "--name", "demo", "--version", "1.0.0", "--ws", run, "--isolated").require()
    result = run / "dv/rtl/functional/interfaces/reg_iface/results/smoke"
    result.mkdir(parents=True)
    (result / "coverage.dat").write_text("unrecorded input")
    coverage = Coverage(CoverageRequest(tmp_path, run, "run"))
    assert coverage.databases()[:2] == ([], ["smoke"])
    rejected = cli.execute("coverage", "--run", "--ws", run, "--itf", "reg_iface", "--isolated")
    assert rejected.exit_code != 0 and "no current coverage databases" in rejected.stderr
    assert not coverage.root.exists()


def test_coverage_public_cli_reads_selected_run_via_current_config(tmp_path):
    """Read the selected workspace without inventing a missing coverage report."""
    run = tmp_path / "run"
    cli = CLIClient()
    cli.execute("config", "--init", "--name", "demo", "--version", "1.0.0", "--ws", run, "--isolated").require()
    result = cli.execute("coverage", "--ws", run, "--summary", "--itf", "reg_iface", "--isolated")
    assert result.exit_code != 0
    assert "coverage summary missing" in result.stderr


def test_coverage_resolves_source_identity():
    """Never assign ambiguous annotated filenames to DUT or TB by guesswork."""
    dut = {"design/one/common.sv", "design/two/common.sv", "design/top.sv"}
    tb = {"dv/tb/common.sv", "dv/tb/harness.sv"}
    for path, scope in (("common.sv", "other"), ("one/common.sv", "dut"),
                        ("tb/common.sv", "tb"), ("top.sv", "dut"),
                        ("harness.sv", "tb"), ("missing.sv", "other")):
        assert Coverage._scope({"file": path}, dut, tb) == scope


def test_axi_coverage_missing_report(tmp_path):
    """AXI Full reaches the same reader and does not fabricate a report."""
    run = tmp_path / "run"
    cli = CLIClient()
    cli.execute("config", "--init", "--name", "demo", "--kind", "soc", "--ws", run, "--isolated").require()
    result = cli.execute("coverage", "--ws", run, "--summary", "--itf", "axi", "--isolated")
    assert result.exit_code != 0
    assert "coverage summary missing" in result.stderr


def test_coverage_indexed_source_classification_matches_reference():
    dut = {f"design/block{i}/cell{i % 9}.sv" for i in range(500)} | {"design/top.sv"}
    tb = {"dv/tb/cell1.sv", "dv/tb/harness.sv", "design/top.sv"}
    names = {"top.sv", "harness.sv", "cell1.sv", "missing.sv", "tb/cell1.sv", *dut}
    assert Coverage._scopes(names, dut, tb) == {
        name: Coverage._scope({"file": name}, dut, tb) for name in names}
