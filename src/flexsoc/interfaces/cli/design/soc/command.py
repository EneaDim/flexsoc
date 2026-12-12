"""Click adapter for the native SoC composition lifecycle."""
from __future__ import annotations

import sys
from pathlib import Path

import click

from flexsoc.api.design.soc.api import SocAPI
from flexsoc.interfaces.cli.design.soc.rendering import SocRenderer
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.tasks.design.soc.soc import SocRequest


class SocCLI:
    """Own the Click action, one API invocation and independent rendering."""

    def __init__(self, api: SocAPI | None = None):
        """Store the API and renderer for this public command."""
        self.api = api or SocAPI()
        self.renderer = SocRenderer()

    def run(self, argv: list[str]) -> int:
        """Invoke Click with normal usage and technical error exit codes."""
        try:
            command.main(args=argv, prog_name="fx soc", standalone_mode=False, obj=self)
            return 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Compose selected IP releases in a SoC workspace.

\b
WORKFLOW
  1. SETUP     Create editable soc.hjson and xbar.hjson.
  2. EDIT      Specify external wiring and explicit address windows.
  3. IMPORT    Verify and materialize the selected historical L2 inputs.
  4. VALIDATE  Accept the composition against the verified import.
  5. RUN       Generate the selected TL-UL, RegIface, AXI4-Lite or AXI4 crossbar and top.
  6. INSPECT   Read --summary or --show without writes.

\b
QUICK START
  export FLEXSOC_WS="$PWD/workspace/runs/demo_soc"
  fx config --init --name demo_soc --kind soc
  # Author one active-low clock/reset domain, then fx config --validate.
  fx config --itf tlul
  fx soc --setup
  # Edit the authored HJSON files.
  fx soc --import --library hw/ips
  fx soc --validate
  fx soc --run
  fx flist --run
  fx graph --run
  fx soc --show --json

\b
FILES / RESULTS
  Authored: RUN/design/soc/{soc.hjson,xbar.hjson}
  Imported: RUN/design/soc/imports.json and RUN/design/rtl/dependencies/
  RTL: RUN/design/rtl/interfaces/<itf>/{<name>.sv,xbar/*.sv}
  Native input and provenance: RUN/.fx/soc/<itf>/
  Native attempts: RUN/.fx/soc/logs/
  Ordered RTL inputs: RUN/.fx/rtl/<itf>/inputs.f
  Evidence: RUN/.fx/evidence/design/soc/{import/,generation/,}evidence.json

\b
LIMITATIONS / PREREQUISITES
  Requires a SoC Config and the pinned HJSON dependency for import/validate.
  Single-clock 32-bit TL-UL, RegIface or AXI4-Lite with native req/rsp hosts.
  Only archived default structural closure is imported. EnableHost=1 is a scope gap.
  Native TLGen generation supports multiple hosts, at least two devices and synchronous
  single-entry FIFO pipeline options. RegIface uses PULP transaction cuts;
  AXI4-Lite uses native full connectivity and optional per-port five-channel cuts.
  AXI4: external masters, on-chip RAM and optional same-width AXI4-Lite ports.
  Use the AXI interface without --ip or --host. No CPU on AXI4 Full yet.
  Optional --ip/--host selects the UART demonstration scaffold.
  Saved interface selection is workspace-local; --isolated requires explicit options.
  Author the pinned Ibex TL-UL profile with ROM/RAM; see docs/tutorials/05_processor_soc.md.
  TL-UL FIFO passthrough has no equivalent in the other fabrics. No asynchronous crossing support or system qualification yet.
  Unsupported configurations fail; views never import, accept or repair files.
""")
@click.option("--setup", is_flag=True, help="Create editable composition templates without overwriting edits.")
@click.option("--import", "import_releases", is_flag=True, help="Verify and materialize selected releases.")
@click.option("--validate", is_flag=True, help="Validate and accept the current composition explicitly.")
@click.option("--run", "produce", is_flag=True, help="Generate the crossbar and SoC top from accepted inputs.")
@click.option("--force", is_flag=True, help="Replace verified generator-owned RTL with --run.")
@click.option("--summary", is_flag=True, help="Compact read-only state (default).")
@click.option("--show", is_flag=True, help="Detailed read-only state and imported sources.")
@click.option("--itf", type=click.Choice(["tlul", "reg_iface", "axi_lite", "axi"]), help="Fabric profile for setup; defaults to the saved workspace interface.")
@click.option("--ip", "ips", multiple=True, help="Optional UART example: INSTANCE=IP/VERSION (repeat with --setup).")
@click.option("--host", help="Select the UART instance acting as host (with --setup).")
@click.option("--library", type=click.Path(path_type=Path), help="Explicit release library (with --import).")
@click.option("--project-root", type=click.Path(path_type=Path), help="Repository root for shared dependencies (with --import or --run; default: enclosing checkout or current directory).")
@click.option("--ws", type=click.Path(path_type=Path), help="Override the selected run.")
@click.option("--json", "as_json", is_flag=True, help="Emit one uncolored JSON document.")
@click.pass_context
def command(ctx: click.Context, setup: bool, import_releases: bool, validate: bool,
            produce: bool, force: bool, summary: bool, show: bool, itf: str | None, ips: tuple[str, ...], host: str | None,
            library: Path | None, project_root: Path | None, ws: Path | None,
            as_json: bool) -> None:
    """Translate Click options into one typed Request and return its Result."""
    if sum((setup, import_releases, validate, produce, summary, show)) > 1:
        raise click.UsageError("choose one of --setup, --import, --validate, --run, --summary, --show")
    if force and not produce:
        raise click.UsageError("--force requires --run")
    if setup and (not itf or bool(ips) != bool(host) or (itf == "axi" and (ips or host))):
        raise click.UsageError("--setup requires a physical interface (saved or --itf); "
                               "--ip and --host are optional together for the UART example")
    if not setup and (itf is not None or ips or host is not None):
        raise click.UsageError("--itf, --ip and --host require --setup")
    if import_releases and library is None:
        raise click.UsageError("--import requires --library")
    if (not import_releases and library is not None) or (not (import_releases or produce) and project_root is not None):
        raise click.UsageError("--library requires --import; --project-root requires --import or --run")
    action = "setup" if setup else "import" if import_releases else "validate" if validate else "run" if produce else "show" if show else "summary"
    request = SocRequest(action, ws, itf, ips, host, library, project_root, force)
    try:
        result = ctx.obj.api.execute(request)
        click.echo(ctx.obj.renderer.render(result, "show" if show else "summary", as_json))
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        raise click.ClickException(str(exc)) from exc
