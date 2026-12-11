"""Public technology catalogue and workspace selection CLI."""
import json
from pathlib import Path
import sys

import click

from flexsoc.api.core.pdk.api import PDKAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.pdk.catalogue import CATALOGUE
from flexsoc.tasks.core.pdk.pdk import PDKRequest


@click.command(name="pdk", cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="Inspect and accept portable technology views. Set ORFS_ROOT first. "
                    "Example: fx pdk --setup --name nangate45; fx pdk --validate.")
@click.option("--list", "listing", is_flag=True, help="List catalogue entries and local availability.")
@click.option("--show", is_flag=True, help="Inspect accepted workspace views or --name catalogue details.")
@click.option("--fetch", is_flag=True, help="Fetch a fixed ORFS commit into a missing ORFS_ROOT (no tool build).")
@click.option("--setup", is_flag=True, help="Create a portable PDK selection without overwriting existing settings.")
@click.option("--validate", is_flag=True, help="Check and accept the selected technology views and file hashes.")
@click.option("--summary", is_flag=True, help="Inspect workspace acceptance and external freshness (default).")
@click.option("--name", type=click.Choice(tuple(CATALOGUE)), help="Select a catalogue technology.")
@click.option("--revision", help="Exact 40-character ORFS source commit for --fetch.")
@click.option("--ws", type=click.Path(path_type=Path), help="Workspace path.")
@click.option("--json", "as_json", is_flag=True, help="Emit a structured JSON result.")
def command(listing, show, fetch, setup, validate, summary, name, revision, ws, as_json):
    """Construct the request, execute its API once and render the observed result."""
    actions = [key for key, flag in (("list", listing), ("show", show), ("fetch", fetch),
               ("setup", setup), ("validate", validate), ("summary", summary)) if flag]
    if len(actions) > 1:
        raise click.UsageError("choose exactly one action")
    try:
        result = PDKAPI().execute(PDKRequest(actions[0] if actions else "summary", ws, name, revision))
    except (OSError, RuntimeError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    if as_json:
        click.echo(json.dumps(result.as_dict(), indent=2, sort_keys=True))
    elif result.status == "CATALOGUE":
        click.echo(render_table("Technology catalogue", ("PDK", "Platform", "Availability", "Reason"),
                   ((key, item["platform"], "AVAILABLE" if item["available"] else "UNAVAILABLE", item.get("reason", "—"))
                    for key, item in result.details.items())))
        if show:
            click.echo(json.dumps(result.details, indent=2, sort_keys=True))
    else:
        click.echo(render_table("PDK", ("Field", "Value"), (("Status", result.status),
                   ("Technology", result.name or "—"), ("Freshness", result.freshness), ("Integrity", result.integrity),
                   *result.details.items())))


class PDKCLI:
    """Adapt the technology command to the existing root CLI dispatch."""

    def run(self, argv: list[str]) -> int:
        """Return the Click exit status and preserve diagnostic messages."""
        try:
            result = command.main(args=argv, prog_name="fx pdk", standalone_mode=False)
            return int(result) if isinstance(result, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code
