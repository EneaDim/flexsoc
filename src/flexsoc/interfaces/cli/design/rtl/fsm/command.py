"""CLI for authored FSM specification and generated RTL/DV collateral."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.api.design.rtl.fsm.api import FSMAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand, workflow_help
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.design.rtl.fsm import FSMRequest


class FSMCLI:
    """Present a single FSM API operation using shared CLI rendering."""

    def __init__(self, api: FSMAPI | None = None):
        """Retain the public API used for each operation."""
        self.api = api if api is not None else FSMAPI()

    def run(self, argv: list[str]) -> int:
        """Run the Click adapter and preserve its exit status."""
        try:
            code = command.main(args=argv, prog_name="fx fsm", standalone_mode=False, obj=self)
            return int(code) if isinstance(code, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help=workflow_help(
                   'Author TXT/CSV FSM inputs; generate SystemVerilog, DOT and DV patterns.',
                   'SETUP → EDIT → VALIDATE → RUN → SHOW.',
                   'fx fsm --setup --name controller\nfx fsm --validate --name controller\nfx fsm --run --name controller\nfx fsm --show --name controller',
                   'RUN/design/rtl/fsm/<name>/; TXT, CSV, SV, GV and pattern JSON.',
                   'Publication to RTL/DV is explicit; no implicit RTL elaboration or simulation.'))
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory.")
@click.option("--name", help="FSM name (also the generated module name).")
@click.option("--setup", is_flag=True, help="Create missing TXT and CSV templates.")
@click.option("--validate", is_flag=True, help="Validate and accept authored TXT and CSV.")
@click.option("--run", "produce", is_flag=True, help="Generate RTL, DOT and DV JSON patterns.")
@click.option("--summary", is_flag=True, help="Read recorded status (default).")
@click.option("--show", is_flag=True, help="Read recorded status and transition patterns.")
@click.option("--publish-rtl", is_flag=True,
              help="With --run, place generated SV files in design/rtl/core explicitly.")
@click.option("--publish-dv", is_flag=True,
              help="With --run, publish a direct-pin native DV scenario and its pattern data.")
@click.option("--json", "as_json", is_flag=True, help="Emit structured JSON.")
@click.pass_context
def command(ctx: click.Context, ws: Path | None, name: str, setup: bool,
            validate: bool, produce: bool, summary: bool, show: bool,
            publish_rtl: bool, publish_dv: bool, as_json: bool) -> None:
    """Construct the typed request and render its actual Result."""
    if not name:
        raise click.UsageError("select --name or configure it in a previous invocation")
    if sum((setup, validate, produce, summary, show)) > 1:
        raise click.UsageError("choose only one FSM action")
    if publish_rtl and not produce:
        raise click.UsageError("--publish-rtl requires --run")
    if publish_dv and not produce:
        raise click.UsageError("--publish-dv requires --run")
    action = ("setup" if setup else "validate" if validate else "run" if produce
              else "show" if show else "summary")
    try:
        result = ctx.obj.api.execute(FSMRequest(action, name, ws, publish_rtl, publish_dv))
    except (OSError, ValueError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from exc
    if as_json:
        click.echo(json.dumps(result.as_dict(), indent=2, sort_keys=True))
        return
    click.echo(render_table("FSM", ("Field", "Value"), (
        ("Name", result.name), ("Status", result.status),
        ("Authored freshness", result.authored.freshness),
        ("Authored integrity", result.authored.integrity),
        ("Generation freshness", result.generation.freshness),
        ("Generation integrity", result.generation.integrity),
        ("Transitions", result.details.get("transitions", "—")),
        ("Steps", result.details.get("steps", "—")),
        *(("Input", path) for path in result.inputs),
        *(("Output", path) for path in result.outputs))))
    if show and result.details.get("patterns"):
        click.echo(render_table("Transition patterns", ("From", "To", "Guard", "Inputs", "Expected"),
                                ((p["from"], p["to"], p["condition"], p["inputs"], p["expected"])
                                 for p in result.details["patterns"])))
