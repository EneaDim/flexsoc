"""Run the actual public FlexSoC lifecycle on a compiled RV32 SoC."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import importlib.util
import json
import os
from pathlib import Path
import shutil
import shlex
import subprocess
import sys
import time
from runpy import run_path

import pytest

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/ibex_boot"


@pytest.mark.e2e
@pytest.mark.parametrize("buffered", (False, True))
@pytest.mark.parametrize("interface", ("tlul", "reg_iface", "axi_lite"))
def test_ibex_boot(tmp_path, buffered, interface):
    """Compile firmware, generate the selected native fabric and observe execution with RTest."""
    missing = [tool for tool in ("fx", "slang", "verilator", "cocotb-config", "verible-verilog-syntax", "verible-verilog-lint") if shutil.which(tool) is None]
    missing += [module for module in ("hjson", "mako", "cocotb", "cocotb_bus")
                if importlib.util.find_spec(module) is None]
    if not (ROOT / "vendor/lowrisc_ibex/rtl/ibex_core.sv").is_file():
        missing.append("pinned Ibex (fx vendor --fetch lowrisc_ibex)")
    if not (shutil.which("riscv32-unknown-elf-gcc") or shutil.which("riscv64-unknown-elf-gcc") or
            (shutil.which("clang") and shutil.which("ld.lld"))):
        missing.append("RV32 cross compiler")
    if missing:
        pytest.skip("native SoC prerequisites unavailable: " + ", ".join(missing))
    run = tmp_path / "run"
    env = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "xdg"))

    def execute(*args, screening=False):
        """Exercise CLI → API → Executor → Task and keep native diagnostics."""
        command = ["fx", *map(str, args), "--ws", str(run), "--isolated"]
        print(f"\n[Ibex E2E] {shlex.join(command)}", flush=True)
        started = time.monotonic()
        if args[:2] == ("rtest", "--run"):
            output = run / "dv/rtl/functional/interfaces" / interface / "results/ibex_boot"
            print(f"[Ibex E2E] Live native log: {output / 'sim.log'}", flush=True)
            print(f"[Ibex E2E] Live control trace: {output / 'control.jsonl'}", flush=True)
        # Only the JSON reader needs stdout captured. Pytest -s exposes the
        # native CLI progress of all actual lifecycle commands immediately.
        result = subprocess.run(command, cwd=ROOT, env=env,
                                stdout=subprocess.PIPE if "--json" in args else None,
                                text=True, timeout=1000)
        print(f"[Ibex E2E] exit={result.returncode}; elapsed={time.monotonic() - started:.2f}s",
              flush=True)
        if screening:
            observed = json.loads(result.stdout)
            assert observed["technical_status"] in {"PASS", "REVIEW", "FAIL"}
            assert result.returncode == (1 if observed["technical_status"] == "FAIL" else 0), args
            assert (observed["freshness"], observed["integrity"], observed["upstream"]) == ("CLEAN", "VERIFIED", "CLEAN")
            return observed["details"]
        if result.returncode != 0:
            # Keep native errors visible in pytest, not just aggregate lint counts.
            lint_logs = []
            if args[0] == "lint":
                for name in ("slang", "verilator"):
                    log = run / "dv/rtl/lint" / interface / name / "tool.log"
                    if log.is_file():
                        errors = [line for line in log.read_text(encoding="utf-8").splitlines()
                                  if "%Error" in line or "error:" in line.lower()]
                        lint_logs.append(f"{log}:\n" + "\n".join(errors))
            pytest.fail("\n".join((repr(args), result.stdout or "", *lint_logs)))
        return result.stdout

    execute("config", "--init", "--name", "demo_soc", "--kind", "soc")
    shutil.copyfile(FIXTURE / "settings.json", run / ".fx/settings.json")
    execute("config", "--validate")
    execute("soc", "--setup", "--itf", interface, "--ip", "uart0=uart/1.0.0",
            "--ip", "gpio0=gpio/1.0.0", "--ip", "timer0=rv_timer/1.0.0", "--host", "uart0")
    directory = run / "design/soc"
    composition = json.loads((FIXTURE / "soc.hjson").read_text())
    xbar = json.loads((FIXTURE / "xbar.hjson").read_text())
    run_path(str(FIXTURE / "profile.py"))["select_fabric"](composition, xbar, interface, buffered)
    (directory / "soc.hjson").write_text(json.dumps(composition))
    (directory / "xbar.hjson").write_text(json.dumps(xbar))
    execute("soc", "--import", "--library", ROOT / "hw/ips")
    imported = json.loads((directory / "imports.json").read_text())
    assert imported["instances"]["cpu0"]["scope"] == "SCOPE_GAP"
    wrapper = "shared/hw/soc/rtl/ibex.sv"
    assert wrapper in imported["sources"] and wrapper in imported["files"]
    assert (run / "design/rtl/dependencies" / wrapper).read_bytes() == (
        ROOT / "hw/soc/rtl/ibex.sv").read_bytes()
    # Static integration RTL belongs to the same sealed source snapshot.
    static_sources = ("storage/fx_prim_ram.sv", "storage/fx_prim_rom.sv", f"soc/adapters/req_rsp_to_{interface}.sv",
                      "soc/memory/soc_memory.sv",
                      "soc/memory/soc_tlul_memory.sv" if interface == "tlul"
                      else "soc/memory/soc_reg_memory.sv")
    for relative in static_sources:
        source = f"shared/hw/ips/prim/{relative}"
        assert source in imported["sources"] and source in imported["files"]
        assert (run / "design/rtl/dependencies" / source).read_bytes() == (
            ROOT / "hw/ips/prim" / relative).read_bytes()
    # Firmware compilation is explicit, never a hidden SoC or RTest operation.
    print(f"[Ibex E2E] Compiling RV32 firmware in {run / 'sw'}", flush=True)
    started = time.monotonic()
    result = subprocess.run([sys.executable, str(FIXTURE / "build.py"), "--ws", str(run)],
                            cwd=ROOT, env=env, text=True, timeout=90)
    print(f"[Ibex E2E] Firmware exit={result.returncode}; "
          f"elapsed={time.monotonic() - started:.2f}s", flush=True)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert (run / "sw/build/boot.elf").is_file()
    execute("soc", "--validate")
    execute("soc", "--run")
    assert not (run / "design/rtl/interfaces" / interface / "xbar/ibex.sv").exists()
    execute("flist", "--run", "--itf", interface)
    execute("graph", "--run", "--itf", interface)
    execute("lint", "--run", "--itf", interface, "--tool", "all")
    execute("lint", "--validate", "--itf", interface, "--tool", "all")
    execute("sdc", "--run", "--itf", interface)
    execute("sdc", "--validate", "--itf", interface)
    for scope in ("cdc", "rdc"):
        result = execute(scope, "--run", "--itf", interface, "--json", screening=True)
        execute(scope, "--validate", "--itf", interface)
        assert result["interface"] == interface and len(result["checks"]) == (17 if scope == "cdc" else 18)
    execute("tb", "--setup", "--itf", interface, "--period-ns", 10)
    execute("tb", "--validate", "--itf", interface)
    execute("rtest", "--setup")
    relative = Path("dv/rtl/functional/scenarios")
    scenarios = run / relative
    (scenarios / "functional.py").unlink()
    for name in ("ibex_boot.py", "ibex_smoke.py", "_uart_timing.py"):
        shutil.copyfile(FIXTURE / relative / name, scenarios / name)
    # Reuse the existing serial peer as authored scenario support, not another RTL DUT.
    shutil.copyfile(FIXTURE.parent / "uart_tlul" / relative / "host_system.py", scenarios / "_uart_peer.py")
    execute("rtest", "--validate")
    execute("rtest", "--run", "--itf", interface, "--test", "ibex_boot", "--no-waves")
    record = json.loads((run / "dv/rtl/functional/interfaces" / interface / "results/ibex_boot/run.json").read_text())
    # The original 115200-baud reference passed 1128 real checks. Changing
    # the serial timing must not remove any of that functional coverage.
    assert record["status"] == "PASS" and record["checks_executed"] >= 1128
    assert record["inputs_applied"] > 0 and record["checks_failed"] == 0
    # The measured values must be present in the real execution artifacts.
    trace = (run / "dv/rtl/functional/interfaces" / interface /
             "results/ibex_boot/control.jsonl")
    measurements = [event for line in trace.read_text().splitlines()
                    if (event := json.loads(line)).get("op") == "measurement"
                    and event.get("name", "").startswith("ibex.workload_")]
    assert [event["name"] for event in measurements] == [
        "ibex.workload_cycles", "ibex.workload_retired"]
    cycles, retired = (event["actual"] for event in measurements)
    assert 0 < retired <= cycles <= 200000
    print(f"[Ibex E2E] {interface} buffered={buffered}: "
          f"cycles={cycles}, retired={retired}, CPI={cycles / retired:.3f}, "
          f"IPC={retired / cycles:.3f}", flush=True)
    # Image edits must invalidate the accepted hardware input before regeneration.
    with (directory / "rom.hex").open("a") as stream:
        stream.write("00000000\n")
    state = json.loads(execute("soc", "--show", "--json"))
    assert state["composition_evidence"]["freshness"] == "STALE"
