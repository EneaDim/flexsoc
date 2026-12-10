"""Click entrypoint for the authored model lifecycle."""
from __future__ import annotations

import json
import sys
from pathlib import Path
import click

from flexsoc.api.design.model.api import ModelAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.design.model.rendering import ModelRenderer
from flexsoc.tasks.design.model.model import ModelRequest


class ModelCLI:
    """Own one model API invocation and its presentation."""

    def __init__(self, api: ModelAPI | None = None):
        """Keep one API and renderer for the selected CLI invocation."""
        self.api = api or ModelAPI()
        self.renderer = ModelRenderer()

    def run(self, argv: list[str]) -> int:
        """Call the Click adapter and return its shell exit status."""
        try:
            outcome = command.main(args=argv, prog_name="fx model", standalone_mode=False, obj=self)
            return int(outcome) if isinstance(outcome, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]}, help="""Manage authored model sources and their run-local evidence.

\b
WORKFLOW
  1. SETUP     Create the selected language scaffold (no acceptance).
  2. EDIT      Modify authored sources in your editor.
  3. VALIDATE  Accept source fingerprints without running tools.
  4. INSPECT   Read existing model sources and Evidence.


\b
QUICK START
  export FLEXSOC_WS="$PWD/runs/dev"
  fx model --setup --lang python
  fx model --validate
  fx model --show
  fx model --show --json

\b
FILES / RESULTS
  Authored: RUN/design/model/
  Evidence: RUN/.flexsoc/evidence/design/model/

\b
LIMITATIONS / PREREQUISITES
  --force replaces only selected authored scaffold files.
  No implicit Spec/Trace/RTL execution or mandatory accepted Config.
  Use fx mtest --run to execute model tests.
""")
@click.option("--setup", is_flag=True, help="Create missing scaffold files.")
@click.option("--lang", type=click.Choice(("python", "c", "octave", "matlab")), default=None, help="Scaffold language (setup only).")
@click.option("--force", "-f", is_flag=True, help="Replace authored scaffold files (setup only).")
@click.option("--validate", is_flag=True, help="Accept current authored files through Evidence.")
@click.option("--summary", is_flag=True, help="Read compact status (default).")
@click.option("--show", is_flag=True, help="Read detailed status.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory; overrides selection.")
@click.option("--json", "as_json", is_flag=True, help="Render one JSON object without ANSI codes.")
@click.pass_context
def command(ctx: click.Context, setup: bool, lang: str | None,
            force: bool, validate: bool, summary: bool, show: bool,
            ws: Path | None, as_json: bool) -> None:
    """Construct one request, call the API once, and render the returned Result."""
    if sum((setup, validate, summary, show)) > 1:
        raise click.UsageError("choose one of --setup, --validate, --summary, --show")
    if force and not setup:
        raise click.UsageError("--force requires --setup")
    if lang is not None and not setup:
        raise click.UsageError("--lang requires --setup")
    action = "setup" if setup else "validate" if validate else "show" if show else "summary"
    request = ModelRequest(action=action, run_dir=ws,
                    lang=lang or "python", force=force)
    try:
        result = ctx.obj.api.execute(request)
        click.echo(ctx.obj.renderer.render(result, "show" if show else "summary", as_json))

    except (ValueError, FileNotFoundError, FileExistsError, OSError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
