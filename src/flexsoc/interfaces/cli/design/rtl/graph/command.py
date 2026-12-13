"""Public CLI for one Slang elaborated RTL graph."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from flexsoc.tasks.config.context import repository_root

import click

from flexsoc.api.design.rtl.graph.api import GraphAPI
from flexsoc.interfaces.cli.review import ReviewCommand
from flexsoc.interfaces.cli.help import workflow_help
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES
from flexsoc.tasks.design.rtl.graph.graph import GraphRequest


class GraphCLI:
    """Call the Graph API once and present an interface-specific result."""

    def __init__(self, api: GraphAPI | None = None):
        """Keep one execution API and no secondary CLI dispatcher."""
        self.api = api or GraphAPI()

    def run(self, argv: list[str]) -> int:
        """Return the result code from the public Click command."""
        try:
            output = command.main(args=argv, prog_name="fx graph", standalone_mode=False, obj=self)
            return int(output) if isinstance(output, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=ReviewCommand, review_stage="graph", context_settings={"help_option_names": ["-h", "--help"]},
               help=workflow_help(
                   'Elaborate a saved Slang filelist into a reusable per-interface graph and symbolic boundary.',
                   'VALIDATE or RUN → SHOW / REPORT. Inspect clocks, resets and I/O associations.',
                   'fx graph --run --itf tlul\nfx graph --validate --itf tlul\nfx graph --view --itf tlul',
                   'RUN/design/rtl/interfaces/<itf>/graph/: ast.json.gz (legacy: ast.json), graph.json, slang.log.',
                   'Requires a current filelist and Slang for production. The report does not elaborate RTL.'))
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory, otherwise selected run.")
@click.option("--project-root", type=click.Path(path_type=Path), default=repository_root,
              help="Repository root containing pinned RTL libraries.")
@click.option("--run", "produce", is_flag=True, help="Run Slang once and publish AST plus symbolic boundary index.")
@click.option("--validate", is_flag=True, help="Renew current Evidence or elaborate a changed, current Filelist.")
@click.option("--summary", is_flag=True, help="Read the saved graph status (default).")
@click.option("--show", is_flag=True, help="Show elaborated boundary pins and events.")
@click.option("--itf", type=click.Choice(RTL_INTERFACES), default="reg_iface", help="Select one interface.")
@click.option("--force", is_flag=True, help="Replace only this interface graph with --run.")
@click.option("--json", "as_json", is_flag=True, help="Display the result as JSON.")
@click.pass_context
def command(ctx: click.Context, ws: Path | None, project_root: Path, produce: bool,
            validate: bool, summary: bool, show: bool, itf: str, force: bool, as_json: bool) -> None:
    """Construct one Request and render exactly one API result."""
    if sum((produce, validate, summary, show)) > 1:
        raise click.UsageError("select one graph action")
    if force and not produce:
        raise click.UsageError("--force requires --run")
    action = "run" if produce else "validate" if validate else "show" if show else "summary"
    try:
        result = ctx.obj.api.execute(GraphRequest(action, ws, itf, project_root, force))
    except (OSError, ValueError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
    if as_json:
        click.echo(json.dumps(result.as_dict(), indent=2))
    else:
        click.echo(render_table("RTL graph", ("Field", "Value"), (
            ("Top", result.top), ("Interface", result.interface), ("Evidence", "INVALID" if result.status == "CORRUPT" else result.status),
            ("Instances", len(result.instances)), ("Ports", len(result.ports)),
            ("Unresolved events", len(result.unresolved_events)),
            ("Boundary", "AVAILABLE" if result.boundary is not None else result.boundary_error or "NOT_RECORDED"),
            ("Reason", result.reason or "—"),
            ("AST", result.ast),
            ("Index", result.index))))
        if result.clock_reset_issues:
            click.echo(render_table("Clock/reset intent — REVIEW", ("Diagnostic",),
                                    ((issue,) for issue in result.clock_reset_issues)))
        if show and result.clock_candidates:
            click.echo(render_table("Observed clock/reset candidates", ("Clock", "Reset", "Polarity"),
                                    ((d["clock"], d.get("reset", "—"), d.get("reset_polarity", "—"))
                                     for d in result.clock_candidates)))
        if show and result.ports:
            click.echo(render_table("Boundary ports", ("Port", "Direction", "Role", "Symbolic type"),
                                    ((port["name"], port["direction"], port["role"],
                                      port.get("datatype", "—") + (" " + port["dimensions"] if port.get("dimensions") else ""))
                                     for port in result.ports)))
