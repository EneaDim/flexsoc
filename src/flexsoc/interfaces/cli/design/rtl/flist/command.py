"""Public CLI for one persisted SystemVerilog source closure."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.api.design.rtl.flist.api import FilelistAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.design.rtl.flist.flist import FilelistRequest
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES


class FilelistCLI:
    """Call the Filelist API once and render its observed result."""

    def __init__(self, api: FilelistAPI | None = None):
        """Keep the typed API as the sole execution boundary."""
        self.api = api or FilelistAPI()

    def run(self, argv: list[str]) -> int:
        """Return the Click exit status without an intermediate dispatcher."""
        try:
            output = command.main(args=argv, prog_name="fx flist", standalone_mode=False, obj=self)
            return int(output) if isinstance(output, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Generate one Slang source closure; summary and show are read-only.

\b
FILES / RESULTS
  Optional ordered input: RUN/.flexsoc/rtl/<itf>/inputs.f
  Resolved filelist: RUN/design/rtl/interfaces/<itf>/flist/rtl.f
""")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory, otherwise selected run.")
@click.option("--project-root", type=click.Path(path_type=Path), default=Path.cwd,
              help="Repository root containing pinned RTL libraries.")
@click.option("--run", "produce", is_flag=True, help="Run Slang and publish one interface filelist.")
@click.option("--validate", is_flag=True, help="Check the saved closure without invoking Slang.")
@click.option("--summary", is_flag=True, help="Show recorded status (default).")
@click.option("--show", is_flag=True, help="Show ordered source and include paths.")
@click.option("--itf", type=click.Choice(RTL_INTERFACES), default="reg_iface", help="Selected bus interface.")
@click.option("--force", is_flag=True, help="Replace this interface's filelist with --run.")
@click.option("--json", "as_json", is_flag=True, help="Display the technical result as JSON.")
@click.pass_context
def command(ctx: click.Context, ws: Path | None, project_root: Path, produce: bool,
            validate: bool, summary: bool, show: bool, itf: str, force: bool, as_json: bool) -> None:
    """Construct one Request, call its API and present the resulting snapshot."""
    if sum((produce, validate, summary, show)) > 1:
        raise click.UsageError("select one filelist action")
    if force and not produce:
        raise click.UsageError("--force requires --run")
    action = "run" if produce else "validate" if validate else "show" if show else "summary"
    try:
        result = ctx.obj.api.execute(FilelistRequest(action, ws, itf, force, project_root))
    except (OSError, ValueError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
    if as_json:
        click.echo(json.dumps(result.as_dict(), indent=2))
    else:
        click.echo(render_table("RTL filelist", ("Field", "Value"), (
            ("Top", result.top), ("Interface", result.interface), ("Evidence", "INVALID" if result.status == "CORRUPT" else result.status),
            ("Sources", len(result.sources)), ("Slang", result.version or "—"), ("File", result.path))))
        if show and result.sources:
            click.echo(render_table("Ordered RTL sources", ("#", "Path"),
                                    ((index, path) for index, path in enumerate(result.sources, 1))))
