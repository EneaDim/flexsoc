"""CLI adapter for authored functional RTL core sources."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.api.design.rtl.ip.api import RTLCoreAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.design.rtl.ip.rendering import RTLRenderer
from flexsoc.tasks.design.rtl.ip.ip import RTLRequest


class RTLCLI:
    """Execute and render one public RTL core request."""

    def __init__(self, api: RTLCoreAPI | None = None):
        """Construct the stage API and its read-only renderer."""
        self.api = api or RTLCoreAPI()
        self.renderer = RTLRenderer()

    def run(self, argv: list[str]) -> int:
        """Return the Click command exit status."""
        try:
            outcome = command.main(args=argv, prog_name="fx rtl", standalone_mode=False, obj=self)
            return int(outcome) if isinstance(outcome, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]}, help="""Manage editable RTL functional core sources and Evidence.

\b
WORKFLOW
  1. SETUP     Create the configured functional core scaffold without accepting it.
  2. EDIT      Edit the core and add modules, headers and data as needed.
  3. VALIDATE  Accept all authored core sources; no RTL tool is run.
  4. TOP       Generate one bus-specific top using Slang AST/CST.
  5. INSPECT   Read the authored source snapshot and Evidence.

\b
QUICK START
  fx rtl --setup
  fx rtl --validate
  fx rtl --show
  fx rtl --top --itf reg_iface
  fx rtl --top --itf tlul
  fx rtl --top --itf axi_lite
  fx rtl --show --json

\b
FILES / RESULTS
  Authored: RUN/design/rtl/core/ (authored source tree)
  Evidence: RUN/.fx/evidence/design/rtl/

\b
LIMITATIONS / PREREQUISITES
  Top generation requires Slang and current generated CSR RTL where applicable.
  Prior core acceptance is not required for generation.
  Core selection: fx config --core-file PATH --core-module MODULE
  The default is <name>_core.sv / <name>_core; custom paths are relative to core/.
  Generated files are not proof of full top elaboration or DV RTL.
  --setup --force replaces only the configured core scaffold.
""")
@click.option("--setup", is_flag=True, help="Create the authored core scaffold.")
@click.option("--force", "-f", is_flag=True,
              help="Replace scaffold-owned sources on setup or existing outputs on top.")
@click.option("--validate", is_flag=True, help="Accept all authored core files.")
@click.option("--top", is_flag=True, help="Generate one CSR bus integration top (requires Slang).")
@click.option("--itf", type=click.Choice(("reg_iface", "tlul", "axi_lite")), help="Top bus interface (default: reg_iface).")
@click.option("--summary", is_flag=True, help="Read compact core status (default).")
@click.option("--show", is_flag=True, help="Read source paths and Evidence.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory; overrides selection.")
@click.option("--json", "as_json", is_flag=True, help="Print structured JSON.")
@click.pass_context
def command(ctx: click.Context, setup: bool, force: bool,
            validate: bool, top: bool, itf: str | None, summary: bool, show: bool, ws: Path | None, as_json: bool) -> None:
    """Build one Request, call the API once, and render its Result."""
    if sum((setup, validate, top, summary, show)) > 1:
        raise click.UsageError("select one RTL core operation")
    if force and not (setup or top):
        raise click.UsageError("--force requires --setup or --top")
    if itf is not None and not top:
        raise click.UsageError("--itf requires --top")
    action = "setup" if setup else "validate" if validate else "top" if top else "show" if show else "summary"
    try:
        result = ctx.obj.api.execute(RTLRequest(action=action, run_dir=ws,
                                            force=force, interface=itf or "reg_iface"))
        click.echo(ctx.obj.renderer.render(result, "show" if show else "summary", as_json))
        if result.status in {"FAILED", "NOT_RUN", "MISSING"}:
            raise click.exceptions.Exit(1)
    except (ValueError, FileNotFoundError, FileExistsError, OSError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
