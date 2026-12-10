"""Public independent lifecycle and real native positive/negative proof checks."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import os
import shutil
from pathlib import Path

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.executors.process import snapshot_files


def test_setup_validate_and_read_only(tmp_path, capsys, monkeypatch):
    """Acceptance detects added/edited authored sources without running EDA."""
    cli, run = FlexSoCCLI(), tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "example"]) == 0
    assert cli(["formal", "--setup"]) == 0
    folder = run / "dv/rtl/formal"
    checker = folder / "vip/checker.sv"
    checker.write_text("// authored formal collateral\n")
    assert cli(["formal", "--setup"]) == 0
    assert checker.read_text() == "// authored formal collateral\n"
    assert cli(["formal", "--validate"]) == 0
    capsys.readouterr()
    before = snapshot_files(run)
    assert cli(["formal", "--show", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["accepted"] == "CLEAN" and result["status"] == "NOT_RUN"
    assert snapshot_files(run) == before
    (folder / "tb/added.sv").write_text("// additional bind\n")
    assert cli(["formal", "--summary", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["accepted"] == "STALE"
    assert cli(["formal", "--run"]) != 0
    assert not (folder / "results").exists()


@pytest.mark.parametrize("case", ["good", "bad", "concurrent", "unbound", "unbound_same_label"])
def test_real_bound_obligation(case, tmp_path, capsys, monkeypatch):
    """Use a real RTL closure and proof engine; false properties cannot PASS silently."""
    missing = [name for name in ("slang", "yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout")
               if not shutil.which(name)]
    if missing:
        pytest.skip("FORMAL tools unavailable: " + ", ".join(missing))
    cli, run = FlexSoCCLI(), tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "tiny"]) == 0
    settings = run / ".flexsoc/settings.json"
    data = json.loads(settings.read_text())
    data["clock_domains"] = [{"name": "main", "clock": "clk_i", "reset": "rst_ni", "reset_polarity": "active_low"}]
    data["csr_banks"] = {}
    settings.write_text(json.dumps(data))
    core = run / "design/rtl/core/tiny_core.sv"
    core.parent.mkdir(parents=True)
    core.write_text('`include "prim_assert.sv"\n' + "module tiny_core(input logic clk_i, rst_ni, output logic q_o);\n"
                    "always_ff @(posedge clk_i or negedge rst_ni)\n"
                    "  if (!rst_ni) q_o <= 0; else q_o <= 1;\nendmodule\n")
    for args in (("config", "--validate"), ("rtl", "--validate"),
                 ("rtl", "--top", "--itf", "reg_iface"), ("flist", "--run", "--itf", "reg_iface"),
                 ("formal", "--setup")):
        assert cli(list(args)) == 0, args
    folder = run / "dv/rtl/formal"
    prop = ("always @(posedge clk_i) if (rst_ni) Check_A: assert (q_o || !past_valid);" if case in ("good", "unbound", "unbound_same_label") else
            "always @(posedge clk_i) if (rst_ni) Check_A: assert (!q_o);" if case == "bad" else
            "Check_A: assert property (@(posedge clk_i) disable iff (!rst_ni) !q_o);")
    (folder / "vip/check.sv").write_text(
        "module tiny_check(input logic clk_i, rst_ni, q_o);\n"
        "logic past_valid = 0;\nalways @(posedge clk_i) past_valid <= rst_ni;\n"
        + prop + "\nalways @(posedge clk_i) if (rst_ni) Check_C: cover (q_o);\nendmodule\n")
    if case not in ("unbound", "unbound_same_label"):
        (folder / "tb/bind.sv").write_text("bind tiny_core tiny_check u_check(.clk_i(clk_i), .rst_ni(rst_ni), .q_o(q_o));\n")
    else:
        anchor_label = "Check_A" if case == "unbound_same_label" else "Anchor_A"
        (folder / "vip/anchor.sv").write_text(
            "module tiny_anchor(input logic clk_i, rst_ni, q_o);\n"
            "logic past_valid = 0;\nalways @(posedge clk_i) past_valid <= rst_ni;\n"
            f"always @(posedge clk_i) if (rst_ni) {anchor_label}: assert (q_o || !past_valid);\nendmodule\n")
        (folder / "tb/bind.sv").write_text("bind tiny_core tiny_anchor u_anchor(.clk_i(clk_i), .rst_ni(rst_ni), .q_o(q_o));\n")
    assert cli(["formal", "--validate"]) == 0
    capsys.readouterr()
    diagnostic = os.environ.get("FLEXSOC_FORMAL_DIAGNOSTIC") == "1"
    policy = ["--allow-unpinned"] if diagnostic else []
    if diagnostic:
        # On an actually mismatched installation, also exercise the strict refusal.
        from flexsoc.tasks.dv.rtl.formal.sby import probe_toolchain
        probe_dir = tmp_path / "probe"
        probe_dir.mkdir()
        lock = TEST_REPOSITORY / "src/flexsoc/tasks/core/toolchain/toolchain.lock"
        probe = probe_toolchain(probe_dir, lock, False)
        if probe.get("diagnostic_code") == "PIN_MISMATCH":
            assert cli(["formal", "--run", "--scope", "ip", "--itf", "reg_iface", "--mode", "prove", "--json"]) == 1
            blocked = json.loads(capsys.readouterr().out)["records"][0]
            assert blocked["diagnostic_code"] == "PIN_MISMATCH" and not blocked["engine_started"]
            assert blocked["toolchain_status"] == "MISMATCH" and blocked["tools"]
    code = cli(["formal", "--run", "--scope", "ip", "--itf", "reg_iface", "--mode", "prove", "--json", *policy])
    result = json.loads(capsys.readouterr().out)
    props = [p for r in result["records"] for p in r["properties"] if "Check_A" in p["id"]]
    assert props
    assert all(r["engine_started"] and r["frontend"] in ("BUILTIN", "PLUGIN") for r in result["records"]), json.dumps(result, indent=2)
    assert all(r["execution_policy"] == ("DIAGNOSTIC" if diagnostic else "PINNED_ONLY") for r in result["records"])
    if not diagnostic:
        assert all(r["toolchain_status"] == "PINNED" for r in result["records"])
    if case == "good":
        assert code == 0 and all(p["status"] == "PROVEN" for p in props), json.dumps(result, indent=2)
        assert cli(["formal", "--run", "--scope", "ip", "--itf", "reg_iface", "--mode", "bmc", "--json", *policy]) == 0
        bounded = json.loads(capsys.readouterr().out)
        assert any(p["status"] == "UNKNOWN" and p.get("bounded_status") == "PASS"
                   for r in bounded["records"] for p in r["properties"] if "Check_A" in p["id"])
        cover_code = cli(["formal", "--run", "--scope", "ip", "--itf", "reg_iface", "--mode", "cover", "--json", *policy])
        covered = json.loads(capsys.readouterr().out)
        assert cover_code == 0, json.dumps(covered, indent=2)
        assert any(p.get("authored_label") == "ResetReleased_0_C" and p["status"] == "COVERED"
                   and p.get("declared_source") and p.get("trace")
                   for r in covered["records"] for p in r["properties"]), covered
        assert any(p["status"] == "COVERED" and "Check_C" in p["id"]
                   for r in covered["records"] for p in r["properties"]), covered
        before = snapshot_files(run)
        gate = cli(["formal", "--summary", "--scope", "ip", "--itf", "reg_iface", "--require-eligible", "--json"])
        closure = json.loads(capsys.readouterr().out)
        assert gate == (1 if diagnostic else 0), closure
        assert closure["acceptance"] == ("NOT_ELIGIBLE" if diagnostic else "ELIGIBLE"), closure
        assert snapshot_files(run) == before
        # An edited authored checker invalidates the previously recorded proof.
        checker = folder / "vip/check.sv"
        checker.write_text(checker.read_text() + "// changed after proof\n")
        assert cli(["formal", "--summary", "--scope", "ip", "--itf", "reg_iface", "--require-eligible", "--json"]) == 1
        stale = json.loads(capsys.readouterr().out)
        assert stale["accepted"] == "STALE" and stale["acceptance"] == "NOT_ELIGIBLE"
    elif case in ("unbound", "unbound_same_label"):
        missing = [p for p in props if p["status"] == "NOT_RUN"]
        assert code != 0 and len(missing) == 1, result
        assert "not elaborated" in missing[0].get("diagnostic", "")
        assert "/vip/check.sv:" in missing[0]["declared_source"]
        assert all(r["native_status"] == "PASS" for r in result["records"]), json.dumps(result, indent=2)
        assert any(p["status"] == "PROVEN" and p.get("authored_label") == anchor_label and
                   "/vip/anchor.sv:" in p.get("declared_source", "")
                   for r in result["records"] for p in r["properties"]), result
    else:
        assert code != 0
        if case == "concurrent" and all(p["status"] == "NOT_RUN" for p in props):
            # Accept a native, specific frontend limitation only, not a missing tool,
            # pin mismatch, disabled macro, missing bind or arbitrary NOT_RUN.
            assert all(r.get("diagnostic_code") == "UNSUPPORTED_SVA" and
                       (Path(r["directory"]) / "tool.log").is_file() for r in result["records"]), json.dumps(result, indent=2)
        else:
            assert all(p["status"] == "FAILED" for p in props), json.dumps(result, indent=2)
            for record in result["records"]:
                for p in record["properties"]:
                    if p["status"] == "FAILED":
                        assert (Path(record["directory"]) / p["trace"]).is_file()


def test_real_slang_command_file(tmp_path):
    """Use real Yosys to check path quoting and native FORMAL statements and unchanged production macro policy."""
    from flexsoc.executors.process import ExecutionContext
    from flexsoc.tasks.dv.rtl.formal.sby import probe_toolchain, write_job

    missing = [name for name in ("yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout")
               if not shutil.which(name)]
    if missing:
        pytest.skip("FORMAL tools unavailable: " + ", ".join(missing))
    folder = tmp_path / "attempt with spaces"
    folder.mkdir()
    lock = TEST_REPOSITORY / "src/flexsoc/tasks/core/toolchain/toolchain.lock"
    probe = probe_toolchain(folder, lock, os.environ.get("FLEXSOC_FORMAL_DIAGNOSTIC") == "1")
    assert not probe.get("diagnostic_code"), probe
    rtl = tmp_path / "rtl with spaces"
    includes = tmp_path / "include with spaces"
    rtl.mkdir()
    includes.mkdir()
    (includes / "values.svh").write_text("`define CONST_VALUE 1'b1\n")
    source = rtl / "input design.sv"
    source.write_text('`include "values.svh"\n'
                      '`include "prim_assert.sv"\n'
                      'module example(input logic check_i, output logic value_o);\n'
                      '  assign value_o = `CONST_VALUE;\n'
                      '  `ASSERT_I(Disabled_A, check_i)\nendmodule\n')
    checker = rtl / "bound checker.sv"
    checker.write_text('module example_check(input logic check_i);\n'
                       '  always_comb Enabled_A: assert (check_i);\nendmodule\n'
                       'bind example example_check u_check(.check_i(check_i));\n')
    from flexsoc.templates.engine import templates
    formal = folder / "formal.sv"
    formal.write_text(templates.render("dv/rtl/formal/formal.sv.j2", target="ip", top="example",
                                      default_environment=False, formal_sources=[checker]))
    repo = lock.parents[5]
    macro_includes = (repo / "hw/ips/pkgs", repo / "vendor/lowrisc_ip/ip/prim/rtl")
    job = write_job(folder, "example", (source, formal), (includes, *macro_includes),
                    "prove", 8, 10, False, probe["frontend"])
    cwd = folder / "engine/src"
    cwd.mkdir(parents=True)
    model = cwd.parent / "model"
    model.mkdir()
    script = job.read_text().split("[script]\n", 1)[1]
    (model / "design.ys").write_text(script + "\nopt_expr\nopt_clean\nwrite_json ../model/design.json\n")
    result = ExecutionContext.current().processes.run([probe["tools"]["yosys"]["path"], "-Q", "-T", "-s", "../model/design.ys"],
                         cwd=cwd, capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    data = json.loads((model / "design.json").read_text())
    assert data["modules"]["example"]["ports"]["value_o"]["bits"] == ["1"]
    assertions = [cell for module in data["modules"].values() for cell in module["cells"].values()
                  if cell["type"] in ("$check", "$assert")]
    assert len(assertions) == 1, data


@pytest.mark.parametrize("bad", [False, True])
def test_real_pdr_obligation(bad, tmp_path):
    """Exercise the actual ABC engine for proof and reachable refutation, not an equivalence check."""
    from flexsoc.tasks.dv.rtl.formal.sby import inventory, run_job, PDR_ENGINE
    missing = [name for name in ("yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout")
               if not shutil.which(name)]
    if missing:
        pytest.skip("FORMAL tools unavailable: " + ", ".join(missing))
    source = tmp_path / "formal.sv"
    expression = "!q" if bad else "!previous || q"
    source.write_text("module top(input logic clk, set_i);\n"
                      "logic q = 0, previous = 0;\n"
                      "always @(posedge clk) begin\n"
                      "  q <= q || set_i; previous <= q;\n"
                      f"  Check_A: assert ({expression});\n"
                      "end\nendmodule\n")
    lock = TEST_REPOSITORY / "src/flexsoc/tasks/core/toolchain/toolchain.lock"
    result = run_job(tmp_path, "top", (source,), (), inventory(source.read_text(), native_only=True),
                     "prove", 32, 120, False, lock,
                     os.environ.get("FLEXSOC_FORMAL_DIAGNOSTIC") == "1",
                     obligation_sources=(source,), engine=PDR_ENGINE)
    assert result["engine_started"] and result["engine"] == PDR_ENGINE, result
    for name in ("yosys-abc", "yosys-witness"):
        tool = result["tools"][name]
        assert tool["sha256"] and tool["version_returncode"] == 0 and tool["path"] in result["command"]
    assert "aigsmt bitwuzla\n" in (tmp_path / "job.sby").read_text()
    assert result["native_status"] == ("FAIL" if bad else "PASS"), result
    prop = next(p for p in result["properties"] if p.get("authored_label") == "Check_A")
    assert prop["status"] == ("FAILED" if bad else "PROVEN"), result
    if bad:
        assert prop["trace"] and (tmp_path / prop["trace"]).is_file()
        assert "Solver: bitwuzla" in (tmp_path / "tool.log").read_text()
