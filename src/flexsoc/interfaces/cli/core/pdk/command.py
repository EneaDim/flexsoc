"""Public technology catalogue and workspace selection CLI."""
import json
from pathlib import Path
import sys

import click

from flexsoc.api.core.pdk.api import PDKAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand, workflow_help
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.pdk.catalogue import CATALOGUE
from flexsoc.tasks.core.pdk.pdk import PDKRequest


@click.command(name="pdk", cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help=workflow_help(
                   'Inspect and accept portable technology views.',
                   'LIST installed views → SETUP technology selection → EDIT → VALIDATE → SHOW.',
                   'fx pdk --list\nfx pdk --setup --name sky130\nfx pdk --validate\nfx pdk --show',
                   'RUN/pdk/settings.json and accepted view fingerprints.',
                   'Set ORFS_ROOT to the real platform installation; PDK_ROOT for external views. No implicit download or tool installation.'))
@click.option("--list", "listing", is_flag=True, help="List catalogue entries and local availability.")
@click.option("--show", is_flag=True, help="Inspect accepted workspace views or --name catalogue details.")
@click.option("--fetch", is_flag=True, help="Fetch an exact source revision (ORFS, Ciel or Git; no tool build).")
@click.option("--revisions", is_flag=True, help="List remote Ciel revisions or Git tags explicitly.")
@click.option("--views", is_flag=True, help="Discover views of an installed PDK revision; no download.")
@click.option("--provider", type=click.Choice(("orfs", "ciel", "git")), help="Source provider (fetch defaults to ORFS).")
@click.option("--setup", is_flag=True, help="Create a portable PDK selection without overwriting existing settings.")
@click.option("--validate", is_flag=True, help="Check and accept the selected technology views and file hashes.")
@click.option("--summary", is_flag=True, help="Inspect workspace acceptance and external freshness (default).")
@click.option("--name", type=click.Choice(tuple(CATALOGUE)), help="Select a catalogue technology.")
@click.option("--revision", help="Exact 40-character source commit for --fetch or --views.")
@click.option("--ws", type=click.Path(path_type=Path), help="Workspace path.")
@click.option("--json", "as_json", is_flag=True, help="Emit a structured JSON result.")
def command(listing, show, fetch, revisions, views, provider, setup, validate, summary, name, revision, ws, as_json):
    """Construct the request, execute its API once and render the observed result."""
    actions = [key for key, flag in (("list", listing), ("show", show), ("fetch", fetch),
               ("revisions", revisions), ("views", views), ("setup", setup), ("validate", validate), ("summary", summary)) if flag]
    if len(actions) > 1:
        raise click.UsageError("choose exactly one action")
    try:
        result = PDKAPI().execute(PDKRequest(actions[0] if actions else "summary", ws, name, revision, provider))
    except (OSError, RuntimeError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    if as_json:
        click.echo(json.dumps(result.as_dict(), indent=2, sort_keys=True))
    elif result.status == "CATALOGUE":
        click.echo(render_table("Technology catalogue", ("PDK", "Platform", "Availability", "Reason"),
                   ((key, item["platform"], "AVAILABLE" if item["available"] else "UNAVAILABLE", item.get("reason", "—"))
                    for key, item in result.details.items())))
        if show:
            for technology, item in result.details.items():
                click.echo(render_table(technology, ("Field", "Value"), (
                    ("Library", item["library"]), ("Process", item["node"]),
                    ("Classification", item["classification"]), ("ORFS root", item.get("orfs_root")),
                    ("Driving cell", item["driving_cell"]), ("Tie high", " / ".join(item["tie_hi"])),
                    ("Tie low", " / ".join(item["tie_lo"])),
                    ("Minimum buffer", " / ".join(item["min_buffer"])))))
                if item["corners"]:
                    click.echo(render_table("Catalogue Liberty corners", ("Corner", "View"), item["corners"]))
                if item["lef"]:
                    click.echo(render_table("Physical views", ("LEF",), ((path,) for path in item["lef"])))
                if item["installed_revisions"]:
                    click.echo(render_table("Installed revisions", ("Provider", "Revision"),
                        ((provider, revision) for provider, revisions in item["installed_revisions"].items()
                         for revision in revisions)))
    elif result.action == "views" or (result.action == "fetch" and "counts" in result.details):
        click.echo(render_table("Installed technology views", ("Kind", "Count"), result.details["counts"].items()))
        click.echo(f"Revision: {result.details['revision']}\nRoot: {result.details['root']}")
        if views:
            click.echo(render_table("Liberty views", ("Reference",),
                ((path,) for path in result.details["views"]["liberty"])))
            click.echo("Use --json for the complete installed view inventory.")
    elif "revisions" in result.details or "tag_refs" in result.details:
        click.echo("\n".join(result.details.get("revisions", result.details.get("tag_refs", []))))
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
