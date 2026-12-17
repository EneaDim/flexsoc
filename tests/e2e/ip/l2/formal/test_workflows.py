"""Real CSR access workflows across the three repository fixtures and transports."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
import shutil
from pathlib import Path

import pytest

from tests.support.cli import CLIClient
from scripts.run_ip_flow import fixture_settings, seed_fixture


@pytest.mark.parametrize("profile,interface,scope", [
    (profile, interface, "csr") for profile in ("single", "multi", "ethernet")
    for interface in ("reg_iface", "tlul", "axi_lite")
] + [("single", "reg_iface", "ip"), ("ethernet", "reg_iface", "ip"),
     ("rv_timer", "reg_iface", "csr"), ("uart", "reg_iface", "csr")])
def test_csr_access_workflow(profile, interface, scope, tmp_path, capsys, monkeypatch):
    """Run actual RegGen, RTL, Filelist, prove and cover; never substitute proof results."""
    missing = [name for name in ("slang", "yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout")
               if not shutil.which(name)]
    missing += [name for name in ("hjson", "mako", "mistletoe") if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("FORMAL prerequisites unavailable: " + ", ".join(missing))
    repo = TEST_REPOSITORY
    settings = fixture_settings(profile)
    cli, run = CLIClient(external=True), tmp_path / profile
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", settings["name"]]) == 0
    seed_fixture(run, profile, "design/rtl/csr", "design/rtl/core")
    (run / ".fx/settings.json").write_text(json.dumps(settings))
    authored = repo / "tests/fixtures" / profile / "dv/rtl/formal"
    if authored.is_dir():
        shutil.copytree(authored, run / "dv/rtl/formal")
    for args in (("config", "--validate"), ("csr", "--validate"), ("csr", "--rtl"),
                 ("rtl", "--validate"), ("formal", "--setup"), ("formal", "--validate")):
        assert cli(list(args)) == 0, args
    diagnostic = os.environ.get("FLEXSOC_FORMAL_DIAGNOSTIC") == "1"
    policy = ["--allow-unpinned"] if diagnostic else []
    assert cli(["rtl", "--top", "--itf", interface]) == 0
    assert cli(["flist", "--run", "--itf", interface]) == 0
    assert "dv/rtl/formal" not in (run / "design/rtl/interfaces" / interface / "flist/rtl.f").read_text()
    if scope == "csr":
        capsys.readouterr()
        code = cli(["formal", "--run", "--itf", interface, "--json", *policy])
        result = json.loads(capsys.readouterr().out)
        assert code == 0, json.dumps(result, indent=2)
        for record in result["records"]:
            pdr = interface == "axi_lite" and record["proof_scope"] == "bank_transport" and record["mode"] == "prove"
            assert record["engine"] == ("abc pdr" if pdr else "smtbmc bitwuzla")
            assert ("yosys-abc" in record["tools"]) == pdr
        assert result["counts"]["PROVEN"] > 0 and result["counts"]["COVERED"] > 0
        assert all(r["complete"] and r["evidence"] == "CLEAN" for r in result["records"])
        assert {r["target"] for r in result["records"]} == {"csr_top", *(f"csr_{key}" for key in settings["csr_banks"]),
                                                               *(f"csr_core_{key}" for key in settings["csr_banks"])}
        assert all(r["engine_started"] and r["tools"] for r in result["records"]), json.dumps(result, indent=2)
        assert result["acceptance"] == ("NOT_ELIGIBLE" if diagnostic else "ELIGIBLE"), result
        assert cli(["formal", "--summary", "--itf", interface, "--scope", "csr", "--require-eligible", "--json"]) == (1 if diagnostic else 0)
        assert json.loads(capsys.readouterr().out)["acceptance"] == result["acceptance"]
        assert all(r["elapsed_s"] >= 0 and r["requested_depth"] > 0 and r["timeout_s"] > 0
                   for r in result["records"])
        if profile == "multi" and interface == "reg_iface":
            # The expensive authored IP objectives remain visible, but are not run by CSR.
            assert cli(["formal", "--summary", "--itf", interface, "--scope", "all", "--json"]) == 0
            combined = json.loads(capsys.readouterr().out)
            assert combined["acceptance"] == "NOT_ELIGIBLE"
            ip_targets = [t for t in combined["targets"] if t["target"].startswith("ip")]
            assert {t["target"] for t in ip_targets} == {"ip_frontend", "ip_gearbox", "ip_unpacker", "ip_timing"}
            assert all("PROVE_OR_COVER_MISSING" in t["issues"] for t in ip_targets)
            assert cli(["formal", "--summary", "--scope", "csr", "--itf", interface, "--plain"]) == 0
            summary = capsys.readouterr().out
            assert "Details: fx formal --show" in summary
            assert "PROOF JOBS" not in summary and "Elapsed (s)" not in summary
            assert cli(["formal", "--show", "--scope", "csr", "--itf", interface, "--plain"]) == 0
            details = capsys.readouterr().out
            assert "PROOF JOBS" in details and "Elapsed (s)" in details
        if interface == "reg_iface" and profile in ("single", "ethernet", "rv_timer", "uart"):
            # Negative controls run on separate mutant copies of the actual generated
            # RTL. No mutation of the accepted workspace or replacement of results.
            from flexsoc.tasks.dv.rtl.formal.sby import inventory, run_job

            filelist = (run / "design/rtl/interfaces/reg_iface/flist/rtl.f").read_text().splitlines()
            rtl = tuple(Path(line) for line in filelist if line and not line.startswith("+"))
            includes = tuple(Path(line.removeprefix("+incdir+")) for line in filelist
                             if line.startswith("+incdir+"))
            block = settings["csr_banks"]["main"]["block"]
            core = run / "design/rtl/csr/rtl" / f"{block}_reg_core.sv"
            wrapper = run / "design/rtl/interfaces/reg_iface/csr" / f"{block}_reg_top.sv"
            cases = ([
                ("decoder", core, "addr_hit[ 0] = (reg_addr == DEMO_CTRL_OFFSET);",
                 "addr_hit[ 0] = 1'b0;", "csr_core_main", "CoreDecode_A"),
                ("reset", core, ".RESVAL  (1'h1),", ".RESVAL  (1'h0),",
                 "csr_core_main", "ctrl_en_State_A"),
                ("response", wrapper, ".reg_rsp_o(reg_rsp_o),", ".reg_rsp_o(core_response),",
                 "csr_main", "ResponseNoError_A"),
            ] if profile == "single" else [
                ("registered_qe", core, "assign reg2hw.compare_v0.qe = compare_v0_qe;",
                 "assign reg2hw.compare_v0.qe = 1'b0;", "csr_core_main", "compare_v0_HardwareStrobe_A"),
            ] if profile == "rv_timer" else [
                ("external_re", core, ".re     (rdata_re),", ".re     (1'b0),",
                 "csr_core_main", "rdata_HardwareReadStrobe_A"),
            ] if profile == "uart" else [
                ("w1c", core, "SwAccess(prim_subreg_pkg::SwAccessW1C)",
                 "SwAccess(prim_subreg_pkg::SwAccessRW)", "csr_core_main", "intr_state_tx_underflow_State_A"),
            ])
            for name, original, before, after, target, label in cases:
                job = tmp_path / "mutations" / name
                job.mkdir(parents=True)
                original_text = original.read_text()
                assert before in original_text, name
                mutant = job / original.name
                text = original_text.replace(before, after, 1)
                if name == "response":
                    # Preserve handshake and data but corrupt the bus response code.
                    text = text.replace(f"  {block}_reg_core u_reg_core", "  reg_rsp_t core_response;\n  " + f"{block}_reg_core u_reg_core", 1)
                    text = text.replace("endmodule", "  always_comb begin\n    reg_rsp_o = core_response;\n    reg_rsp_o.error = 1'b1;\n  end\nendmodule", 1)
                mutant.write_text(text)
                positive = next(r for r in result["records"] if r["target"] == target and r["mode"] == "prove")
                harness = Path(positive["directory"]) / "formal.sv"
                negative = run_job(job, positive["top"],
                    (*tuple(mutant if path == original else path for path in rtl), harness),
                    includes, inventory(harness.read_text(), native_only=True), "bmc",
                    positive["requested_depth"], positive["timeout_s"], False,
                    repo / "src/flexsoc/tasks/core/toolchain/toolchain.lock", diagnostic,
                    obligation_sources=(harness,))
                assert negative["engine_started"] and negative["native_status"] == "FAIL", negative
                assert any(p["status"] == "FAILED" and p.get("trace") and
                           p.get("authored_label") == label
                           for p in negative["properties"]), negative
                assert original.read_text() == original_text
        return
    # Optional small IP examples still require real proof and cover closure.
    capsys.readouterr()
    code = cli(["formal", "--run", "--itf", interface, "--scope", scope, "--json", *policy])
    result = json.loads(capsys.readouterr().out)
    assert result["records"]
    assert {r["target"] for r in result["records"]} == {"ip"}
    for record in result["records"]:
        assert record["engine"] == "smtbmc bitwuzla"
        assert record["top"] == settings["name"]
    assert all(r["native_status"] != "ERROR" for r in result["records"]), json.dumps(result, indent=2)
    assert result["counts"]["NOT_RUN"] == 0
    assert all(r["engine_started"] for r in result["records"]), json.dumps(result, indent=2)
    assert {r["mode"] for r in result["records"]} == {"prove", "cover"}
    assert code == 0 and all(r["complete"] for r in result["records"]), json.dumps(result, indent=2)
    assert result["acceptance"] == ("NOT_ELIGIBLE" if diagnostic else "ELIGIBLE"), result
    assert cli(["formal", "--summary", "--itf", interface, "--scope", scope, "--require-eligible", "--json"]) == (1 if diagnostic else 0)
    assert json.loads(capsys.readouterr().out)["acceptance"] == result["acceptance"]
