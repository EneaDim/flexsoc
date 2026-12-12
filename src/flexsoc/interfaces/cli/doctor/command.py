"""Click entry point for read-only toolchain inspection."""

from __future__ import annotations

import sys
from pathlib import Path

from flexsoc.tasks.config.context import repository_root

import click

from flexsoc.api.doctor.api import DoctorAPI
from flexsoc.interfaces.cli.doctor.rendering import DoctorRenderer
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.tasks.doctor.doctor import DoctorRequest


class DoctorCLI:
    """Build one Doctor request and render the result once."""

    def __init__(self, api: DoctorAPI | None = None):
        """Keep the API and presentation dependencies."""
        self.api = api or DoctorAPI()
        self.renderer = DoctorRenderer()

    def run(self, argv: list[str]) -> int:
        """Invoke the public Click command with ordinary exit semantics."""
        try:
            status = command.main(args=argv, prog_name="fx doctor", standalone_mode=False, obj=self)
            return int(status) if isinstance(status, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Inspect installed tools against toolchain.lock (read-only).

\b
WORKFLOW
  1. INSPECT   Read the pinned tool versions and probe local executables.
  2. REVIEW    Compare installed and expected versions; no installations.

\b
QUICK START
  fx doctor
  fx doctor --summary
  fx doctor --show --json

\b
FILES / RESULTS
  Input: src/flexsoc/tasks/core/toolchain/toolchain.lock
  Output: tool observations only (no files written).

\b
LIMITATIONS / PREREQUISITES
  Unverifiable revisions and unparseable version banners are UNKNOWN.
  No install, repair, downloads or automatic acceptance.
""")
@click.option("--project-root", type=click.Path(path_type=Path), default=repository_root,
              help="Repository root containing the pinned toolchain lock.")
@click.option("--summary", is_flag=True, help="Show only status counts.")
@click.option("--show", is_flag=True, help="Show full tool inventory (default).")
@click.option("--json", "as_json", is_flag=True, help="Emit uncolored JSON.")
@click.pass_context
def command(ctx: click.Context, project_root: Path, summary: bool, show: bool,
            as_json: bool) -> None:
    """Turn CLI options into one API call and one rendering."""
    if summary and show:
        raise click.UsageError("choose --summary or --show")
    try:
        request = DoctorRequest(project_root)
        result = ctx.obj.api.execute(request)
        output = ctx.obj.renderer.render(result, "summary" if summary else "show", as_json)
        ok = result.ok
    except (OSError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(output)
    if not ok:
        raise click.exceptions.Exit(2)
