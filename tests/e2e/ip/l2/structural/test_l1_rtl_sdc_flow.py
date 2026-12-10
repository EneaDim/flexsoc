"""Verify functional Trace -> Qualification -> Save -> Load through public CLI."""
from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture, fixture_settings
import importlib.util
import json
import shutil

import pytest


def command(*args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient(external=True).execute(*args)


@pytest.mark.parametrize("profile", ("single", "multi", "ethernet"))
def test_l1_and_rtl_sdc_full_workflow(tmp_path, monkeypatch, profile):
    """Run real L1 and RTL-to-SDC flows in one isolated IP workspace."""
    if shutil.which("slang") is None:
        pytest.skip("Slang executable is unavailable")
    missing = [name for name in ("hjson", "mako", "mistletoe")
               if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("RegGen dependencies unavailable: " + ", ".join(missing))
    repository = TEST_REPOSITORY
    if not (repository / "vendor/opentitan_reggen/util/regtool.py").is_file():
        pytest.skip("vendored RegGen is unavailable")

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    ip = "ethernet" if profile == "ethernet" else "demo"
    run = tmp_path / "runs" / profile
    monkeypatch.setenv("FLEXSOC_WS", str(run))

    def execute(*args):
        """Assert the actual public CLI command succeeds, retaining its diagnostics."""
        code, stdout, stderr = command(*args)
        assert code == 0, (args, stdout, stderr)
        return stdout

    # L1 inputs: Config, authored Spec/Model, real Python Model Tests.
    execute("config", "--init", "--ws", run, "--name", ip, "--version", "1.0.0")
    settings = run / ".flexsoc/settings.json"
    values = json.loads(settings.read_text(encoding="utf-8"))
    values.update(fixture_settings(profile))
    domains = values["clock_domains"]
    settings.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
    seed_fixture(run, profile, "spec", "design/model", "dv/model", "design/rtl/csr", "design/rtl/core")
    execute("config", "--validate")
    for stage in ("spec", "model", "mtest"):
        execute(stage, "--validate")
    execute("mtest", "--run")
    model_tests = json.loads(execute("mtest", "--show", "--json"))
    assert model_tests["status"] == "PASS"
    assert len(model_tests["cases"]) == {"single": 6, "multi": 5, "ethernet": 60}[profile]
    execute("trace", "--run")
    execute("qualify", "--level", "L1", "--run")
    assert (run / ".flexsoc/qualification/L1/qualification.json").is_file()

    # RTL producers stay independent of Qualification L1.
    execute("csr", "--validate")
    for action in ("--rtl", "--sw", "--doc", "--export"):
        execute("csr", action)
    execute("rtl", "--validate")
    if profile == "multi":
        assert (run / "design/rtl/core/dsp/demo_timing_recovery.sv").is_file()
    for interface in ("reg_iface", "tlul", "axi_lite"):
        execute("rtl", "--top", "--itf", interface)
        execute("flist", "--run", "--itf", interface)
        execute("graph", "--run", "--itf", interface)
        execute("sdc", "--run", "--itf", interface)
        sdc = run / "design/rtl/interfaces" / interface / "sdc" / f"{ip}.sdc"
        assert sdc.is_file()
        generated = sdc.read_text(encoding="utf-8")
        assert "create_clock" in generated
        for section in ("PRIMARY CLOCKS", "CLOCK RELATIONSHIPS", "INPUT CONSTRAINTS",
                        "OUTPUT CONSTRAINTS", "TIMING EXCEPTIONS", "UNRESOLVED CONSTRAINTS"):
            assert section in generated
        assert "Add your timing exceptions here" in generated
        execute("sdc", "--validate", "--itf", interface)
        # Independent Slang lint: no implicit graph refresh or other producers.
        graph_before = {path: path.stat().st_mtime_ns for path in
                        (run / "design/rtl/interfaces" / interface / "graph").glob("*") if path.is_file()}
        execute("lint", "--run", "--itf", interface, "--tool", "slang")
        lint_result = json.loads(execute("lint", "--show", "--itf", interface,
                                         "--tool", "slang", "--json"))
        assert lint_result["tools"][0]["status"] == "PASS"
        assert {path: path.stat().st_mtime_ns for path in graph_before} == graph_before
        flist = json.loads(execute("flist", "--summary", "--itf", interface, "--json"))
        graph = json.loads(execute("graph", "--summary", "--itf", interface, "--json"))
        sdc_result = json.loads(execute("sdc", "--show", "--itf", interface, "--json"))
        assert flist["evidence_state"] == "CLEAN"
        assert graph["evidence_state"] == "CLEAN"
        assert sdc_result["status"] in {"GENERATED", "PARTIAL"}
        assert f"Elaborated top ports : {len(graph['ports'])}" in generated
        for port in graph["ports"]:
            name = port["name"]
            assert (f"# Port  : {name}" in generated or
                    f"# Reset: {name}:" in generated or
                    f"# Control: {name}:" in generated or
                    f"[get_ports {{{name}}}]" in generated)
        if profile == "multi":
            assert "set_clock_groups -asynchronous" in generated
            assert all(clock in generated for clock in ("clk_adc_i", "clk_tx_i", "clk_dsp_i"))
        assert "set_clock_uncertainty" in generated
        if profile == "single" and interface == "axi_lite":
            assert sdc_result["status"] == "GENERATED"
            assert not json.loads((sdc.parent / "results/summary.json").read_text())["checks"]["unresolved_ports"]
        assert sdc_result["authored_evidence"] == "CLEAN"
        assert sdc_result["execution_evidence"] == "CLEAN"
        assert len(sdc_result["clocks"]) == len(domains)
        report = sdc.parent / "results/summary.json"
        before = {path: path.stat().st_mtime_ns for path in (sdc, report)}
        execute("sdc", "--summary", "--itf", interface)
        execute("sdc", "--show", "--itf", interface)
        assert {path: path.stat().st_mtime_ns for path in before} == before

    # A separate RTL stage must not invalidate the qualified L1 snapshot.
    qualification = json.loads(execute("qualify", "--show", "--json"))
    assert qualification["status"] == "QUALIFIED"

    # Package only the L1 inputs, even when unrelated RTL artifacts exist.
    library = tmp_path / "hw/ips"
    execute("package", "--save", "--library", library)
    release = library / ip / "1.0.0"
    assert (release / ".flexsoc/qualification/L1/qualification.json").is_file()
    assert not any(name.startswith("design/rtl/") for name in
                   json.loads((release / ".flexsoc/manifest.json").read_text())["files"])

    restored = tmp_path / "runs" / "restored"
    execute("package", "--load", release, "--ws", restored)
    monkeypatch.setenv("FLEXSOC_WS", str(restored))
    assert json.loads(execute("mtest", "--show", "--json"))["status"] == "PASS"
    assert json.loads(execute("config", "--summary", "--json"))["run_dir"] == str(restored)
