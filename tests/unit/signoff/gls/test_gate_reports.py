"""Validate gate wrapper specialization and native VCD metadata parsing."""
import pytest
from flexsoc.tasks.signoff.gls.gls import specialize_wrapper, vcd_scope, vcd_window


def test_gate_wrapper():
    """Remove DUT specialization only, preserving the native wrapper parameters."""
    text = "module demo_tb #(parameter N=1) ();\ndemo #( .N(N) ) u_dut (.clk(clk));\nendmodule\n"
    converted = specialize_wrapper(text, "demo")
    assert "demo_tb #(parameter N=1)" in converted
    assert "demo u_dut (.clk(clk))" in converted
    with pytest.raises(ValueError, match="instantiation"):
        specialize_wrapper("module other; endmodule", "demo")



def test_scope_requires_time(tmp_path):
    """Resolve the actual DUT hierarchy and reject an empty simulation trace."""
    path = tmp_path / "wave.vcd"
    header = "$scope module TOP $end\n$scope module demo_tb $end\n$scope module u_dut $end\n$upscope $end\n$upscope $end\n$upscope $end\n$enddefinitions $end\n"
    path.write_text(header + "#0\n#10\n")
    assert vcd_scope(path, "demo") == "TOP/demo_tb/u_dut"
    path.write_text(header + "#0\n")
    with pytest.raises(ValueError, match="timed DUT scope"):
        vcd_scope(path, "demo")



def test_trace_window(tmp_path):
    """Use recorded ticks and scale rather than simulator wall time."""
    path = tmp_path / "wave.vcd"
    path.write_text("$timescale\n 10 ps\n$end\n$enddefinitions $end\n#5\n0!\n#20\n1!\n")
    assert vcd_window(path)["duration_s"] == pytest.approx(150e-12)
    path.write_text("$timescale 1ns $end\n$enddefinitions $end\n#5\n#4\n")
    with pytest.raises(ValueError, match="nonmonotonic"):
        vcd_window(path)



def test_build_profile_settings(tmp_path):
    """Preserve seed-only settings, reject unknown profiles and accept explicit choices."""
    import json
    from tests.support.cli import CLIClient
    from flexsoc.tasks.signoff.gls.gls import GlsTask, GlsRequest

    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    task = GlsTask(GlsRequest("setup", run))
    task.setup()
    assert task.configuration()["build_profile"] == "balanced"
    task.settings.write_text('{"seed": 1}\n')
    original = task.settings.read_bytes()
    assert task.configuration()["build_profile"] == "balanced"
    assert task.settings.read_bytes() == original
    for profile in ("fast_build", "balanced", "fast_sim"):
        task.settings.write_text(json.dumps({"seed": 1, "build_profile": profile}))
        assert task.configuration()["build_profile"] == profile
    for profile in ("unknown", [], None):
        task.settings.write_text(json.dumps({"seed": 1, "build_profile": profile}))
        with pytest.raises(ValueError, match="build_profile"):
            task.configuration()


def test_legacy_gate_makefile_rejected_before_native_execution(tmp_path):
    """An old harness cannot silently produce a trace with different coverage."""
    from flexsoc.tasks.signoff.gls.gls import run_gls

    (tmp_path / "Makefile").write_text("COMPILE_ARGS += --trace-vcd\n")
    with pytest.raises(ValueError, match="requires --trace-underscore"):
        run_gls(tmp_path, "top", tmp_path, tmp_path, tmp_path, (), tmp_path,
                tmp_path, None, "smoke", 1, {})


def test_generated_wave_formats(tmp_path):
    """Use GNU Make to inspect generated arguments without claiming HDL execution."""
    import shutil
    import subprocess
    import os
    from flexsoc.templates.engine import templates

    if not shutil.which("make"):
        pytest.skip("GNU Make unavailable")
    makefiles = tmp_path / "makefiles"
    makefiles.mkdir()
    (makefiles / "Makefile.sim").write_text("show_flags:\n\t@echo $(COMPILE_ARGS)\n")
    config = tmp_path / "cocotb-config"
    config.write_text(f"#!/bin/sh\nprintf '%s\\n' '{makefiles}'\n")
    config.chmod(0o755)
    (tmp_path / "Makefile").write_text(templates.render(
        "dv/rtl/functional/tb/cocotb/Makefile.j2", top="demo"))
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    for fmt in ("fst", "vcd"):
        args = subprocess.check_output(["make", "show_flags", "FLEXSOC_FILELIST=verified.f",
            f"WAVE_FORMAT={fmt}", "WAVES=1"], cwd=tmp_path, env=env, text=True).split()
        assert f"--trace-{fmt}" in args and "--trace-structs" in args
        assert ("--trace-underscore" in args) == (fmt == "vcd")
        assert "verified.f" in args and "--timing" in args
