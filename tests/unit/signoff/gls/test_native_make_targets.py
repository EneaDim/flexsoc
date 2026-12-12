"""Exercise separate compilation and simulation with a real test-only Makefile."""
from types import SimpleNamespace
import pytest


@pytest.mark.parametrize("profile,opt", (("fast_build", "-O0"), ("balanced", "-O1"), ("fast_sim", "-O2")))
def test_gls_native_make_targets(tmp_path, monkeypatch, profile, opt):
    """Exercise the two real Make calls with a test-only build and result fixture."""
    import shutil
    from flexsoc.executors.process import ExecutionContext
    from flexsoc.tasks.signoff.gls.gls import run_gls

    if not shutil.which("make"):
        pytest.skip("GNU Make unavailable for orchestration fixture")
    monkeypatch.setenv("FLEXSOC_JOBS", "2")
    target = tmp_path / "tb"
    target.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    rtl = tmp_path / "rtl.sv"
    rtl.write_text("module top; endmodule\n")
    (target / "top_tb.sv").write_text("module top_tb; top u_dut (); endmodule\n")
    (target / "nested.mk").write_text('''flags:
\t@printf '%s %s\\n' '$(OPT_FAST)' '$(OPT_SLOW)' > $(FLEXSOC_ARTIFACTS)/build-flags.txt
''')
    (target / "Makefile").write_text('''ifeq ($(WAVE_FORMAT),vcd)
COMPILE_ARGS += --trace-underscore
endif
$(SIM_BUILD)/Vtop:
\t@$(MAKE) -f nested.mk flags
\t@mkdir -p $(@D)
\t@printf 'test-only compile artifact\\n' > $@
$(COCOTB_RESULTS_FILE): $(SIM_BUILD)/Vtop
\t@printf '<testsuite><testcase name="fixture"/></testsuite>\\n' > $@
\t@printf '$$timescale 1 ns $$end\\n$$scope module top_tb $$end\\n$$scope module u_dut $$end\\n$$upscope $$end\\n$$upscope $$end\\n$$enddefinitions $$end\\n#0\\n#20\\n' > $(WAVE_FILE)
\t@printf '{}\\n' > $(FLEXSOC_ARTIFACTS)/config.json
\t@printf '{"status":"PASS"}\\n' > $(FLEXSOC_ARTIFACTS)/control.jsonl
\t@printf '[TB][INPUTS] applied=1\\n[TB][CHECKS] executed=1 failed=0\\n'
''')
    model = tmp_path / "cells.v"
    model.write_text("// test-only cell model\n")
    with ExecutionContext().activate() as ctx:
        report = run_gls(work, "top", target, target, target / "regmap.py", (str(rtl),), rtl, rtl,
                         SimpleNamespace(cell_models=(model,)), "smoke", 1, {}, build_profile=profile)
        assert [row["phase"] for row in ctx.processes.observed] == ["Gate compilation", "Gate simulation / smoke"]
        assert ctx.processes.observed[0]["argv"][-1].endswith("/build/Vtop")
        assert ctx.processes.observed[1]["argv"][-1].endswith("/results.xml")
        for row in ctx.processes.observed:
            assert f"OPT_FAST={opt}" in row["argv"] and "OPT_SLOW=-O0" in row["argv"]
    assert report["build_jobs"] in (1, 2)
    assert report["build_profile"] == profile and report["opt_fast"] == opt
    assert report["opt_slow"] == "-O0"
    assert report["trace_underscore_requested"] is True
    assert (work / "build-flags.txt").read_text().strip() == f"{opt} -O0"
    assert (work / "compile.log").is_file() and (work / "sim.log").is_file()
