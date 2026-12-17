"""Public CLI for authored scenarios and real RTL simulation."""
from __future__ import annotations

import sys
from pathlib import Path

import click

from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES

from flexsoc.api.dv.rtl.functional.api import RTLTestsAPI
from flexsoc.interfaces.cli.dv.rtl.functional.rendering import RTLTestsRenderer
from flexsoc.interfaces.cli.review import ReviewCommand
from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsRequest


class RTLTestsCLI:
    """Route one RTL Tests operation through the public API."""

    def __init__(self, api: RTLTestsAPI | None = None):
        """Keep the API on the CLI boundary."""
        self.api = api or RTLTestsAPI()

    def run(self, argv: list[str]) -> int:
        """Return the Click command status to the shell."""
        try:
            result = command.main(args=argv, prog_name="fx rtest", standalone_mode=False, obj=self)
            return int(result) if isinstance(result, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=ReviewCommand, review_stage="functional", native_report=True, context_settings={"help_option_names": ["-h", "--help"]},
               help="Author native async RTL scenarios and execute Cocotb/Verilator.\n\n"
               "WORKFLOW: SETUP -> EDIT -> VALIDATE -> RUN -> SHOW.\n\n"
               "QUICK START: fx rtest --setup; author functional.py; fx rtest --validate; "
               "fx rtest --run --itf reg_iface --test functional.\n\n"
               "DISCOVERY: fx rtest --show --interfaces; payload keys and HDL bindings.\n\n"
               "REPORT: fx rtest --view --all --itf axi_lite; --report generates without opening.\n\n"
               "WAVE: fx rtest --wave --itf axi_lite --test smoke; later fx rtest --wave. "
               "Auto uses converted VCD for Surfer and native FST for GTKWave; fst2vcd is required for validation. "
               "--prepare-only generates and checks the layout without opening a GUI. "
               "Viewer, backend, format, view and custom layout are remembered per workspace. "
               "Use fx config --show --options or --unset-option rtest.wave_layout; --isolated bypasses preferences.\n\n"
               "COVERAGE: --coverage instruments simulation, fx coverage --run aggregates; --no-coverage disables instrumentation.\n\n"
               "FILES / RESULTS: scenarios/<test>.py or nested Python packages (unique filename stems); interfaces/<itf>/results/<test>/ "
               "contains JUnit, log, FST, configuration, vectors, control trace, optional native coverage and run record.\n\n"
               "LIMITATIONS / PREREQUISITES: Requires accepted TB, filelist, "
               "CSR Python map when banks are present, and real Make, Verilator and Cocotb for simulation.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory; defaults to selected run.")
@click.option("--setup", is_flag=True, help="Create missing editable scenario sources.")
@click.option("--validate", is_flag=True, help="Build, validate and accept authored scenarios without simulation.")
@click.option("--run", "simulate", is_flag=True, help="Compile and simulate one accepted scenario with shared Cocotb runtime/Verilator.")
@click.option("--export-c", is_flag=True, help="Export accepted static CSR configuration as C; no simulation.")
@click.option("--itf", type=click.Choice(RTL_INTERFACES), help="Select RTL interface; remembered across compatible stages.")
@click.option("--test", help="Scenario ID for simulation, C export, waveform or result view/report; remembered per workspace.")
@click.option("--list", "list_tests", is_flag=True, help="List authored Python scenario modules.")
@click.option("--summary", is_flag=True, help="Read recorded results and Evidence.")
@click.option("--show", is_flag=True, help="Read recorded details without executing scenarios.")
@click.option("--report", is_flag=True, help="Generate a standalone HTML report from recorded results; no simulation.")
@click.option("--open", "open_report", is_flag=True, help="Open the generated HTML report in a browser (with --report).")
@click.option("--interfaces", is_flag=True, help="With --show, describe configured streams and payload fields without importing scenarios.")
@click.option("--wave", is_flag=True, help="Validate a recorded waveform and open the selected viewer; never rerun simulation.")
@click.option("--display-backend", type=click.Choice(("auto", "x11", "wayland")), default="auto",
              show_default=True, help="Viewer graphics only: auto prefers X11 on WSL with DISPLAY; otherwise checks Wayland. Remembered.")
@click.option("--wave-format", type=click.Choice(("auto", "fst", "vcd")), default="auto", show_default=True,
              help="Auto: VCD for Surfer, FST for GTKWave. Validate with fst2vcd and reuse a hash-checked conversion cache. Remembered.")
@click.option("--wave-view", type=click.Choice(("functional", "ports", "all", "empty")), default="functional", show_default=True,
              help="Initial layout: grouped functional signals, DUT ports, entire hierarchy (may be large), or no preselected signals. Remembered.")
@click.option("--wave-layout", type=click.Path(path_type=Path, exists=True, dir_okay=False),
              help="Use authored .json signal groups or a native .sucl (Surfer) / .gtkw (GTKWave) layout. Remembered; never overwritten.")
@click.option("--prepare-only", is_flag=True, help="With --wave, validate and prepare viewer files without a GUI; supports --json. Not remembered.")
@click.option("--viewer", type=click.Choice(("surfer", "gtkwave")), default="surfer", show_default=True, help="Viewer for --wave. Remembered per workspace.")
@click.option("--clean", is_flag=True, help="Remove generated simulation outputs only.")
@click.option("--coverage/--no-coverage", default=False, help="Instrument simulation; aggregate afterwards with fx coverage --run.")
@click.option("--waves/--no-waves", default=True, help="Record FST waveform during --run; disable for large simulations.")
@click.option("--seed", type=click.IntRange(min=0), default=None, help="Scenario seed for simulation or C export (default 1).")
@click.option("--timeout", type=click.FloatRange(min=0, min_open=True), default=None, help="Simulation timeout in seconds (default 900).")
@click.option("--json", "as_json", is_flag=True, help="Output structured JSON.")
@click.option("--plain", is_flag=True, help="Print plain text.")
@click.pass_context
def command(ctx, ws, setup, validate, simulate, export_c, itf, test, list_tests,
            summary, show, report, open_report, interfaces, wave, viewer, display_backend, wave_format, wave_view, wave_layout, prepare_only,
            clean, coverage, waves, seed, timeout, as_json, plain):
    """Validate flags, invoke the public API once, and render the actual Result."""
    operations = {"setup": setup, "validate": validate, "run": simulate, "export-c": export_c,
                  "list": list_tests, "summary": summary, "show": show, "report": report, "wave": wave, "clean": clean}
    if sum(operations.values()) > 1:
        raise click.UsageError("select one RTL test operation")
    if interfaces and (not show or test is not None or itf is not None):
        raise click.UsageError("--interfaces requires --show without --test or --itf")
    if test is not None and (setup or validate or list_tests or clean):
        raise click.UsageError("--test requires a simulation, C export or result view/report")
    if open_report and (not report or as_json):
        raise click.UsageError("--open requires --report without --json")
    if clean and itf is None:
        raise click.UsageError("--clean requires --itf")
    if (simulate or wave) and (itf is None or test is None):
        raise click.UsageError("--run/--wave requires --itf and --test")
    if (coverage or timeout is not None) and not simulate:
        raise click.UsageError("--coverage/--timeout requires --run")
    if seed is not None and not (simulate or export_c):
        raise click.UsageError("--seed requires --run or --export-c")
    if (wave and not prepare_only and as_json) or (plain and as_json):
        raise click.UsageError("incompatible output options")
    from click.core import ParameterSource
    if export_c and (not test or ctx.get_parameter_source("itf") == ParameterSource.COMMANDLINE):
        raise click.UsageError("--export-c requires --test without --itf")
    if not simulate and ctx.get_parameter_source("waves") == ParameterSource.COMMANDLINE:
        raise click.UsageError("--waves/--no-waves requires --run")
    if not wave and (prepare_only or any(ctx.get_parameter_source(name) == ParameterSource.COMMANDLINE
            for name in ("viewer", "display_backend", "wave_format", "wave_view", "wave_layout"))):
        raise click.UsageError("viewer options and --prepare-only require --wave")
    action = next((name for name, selected in operations.items() if selected), "summary")
    if interfaces:
        action = "interfaces"
    try:
        result = ctx.obj.api.execute(RTLTestsRequest(action, ws, test,
                            ("all" if export_c else itf or "all"), viewer, coverage, 1 if seed is None else seed,
                            900 if timeout is None else timeout,
                            display_backend=display_backend, wave_format=wave_format,
                            wave_view=wave_view, wave_layout=wave_layout, prepare_only=prepare_only, waves=waves))
        click.echo(RTLTestsRenderer().render(result, as_json, plain=plain))
        if open_report:
            from flexsoc.interfaces.cli.review import open_report as launch_report
            launch_report(result.html_report)
        if simulate and result.status != "PASS":
            raise click.exceptions.Exit(1)
    except (ValueError, OSError, RuntimeError, SyntaxError, ImportError) as exc:
        raise click.ClickException(str(exc)) from exc
