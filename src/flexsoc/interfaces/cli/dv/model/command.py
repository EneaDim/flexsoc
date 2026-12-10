"""Click entrypoint for the authored mtest lifecycle."""
from __future__ import annotations

import json
import sys
from pathlib import Path
import click

from flexsoc.api.dv.model.api import ModelDVAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.dv.model.rendering import ModelTestsRenderer
from flexsoc.tasks.dv.model.tests import ModelTestsRequest


class ModelTestsCLI:
    """Own one mtest API invocation and its presentation."""

    def __init__(self, api: ModelDVAPI | None = None):
        """Keep one API and renderer for the selected CLI invocation."""
        self.api = api or ModelDVAPI()
        self.renderer = ModelTestsRenderer()

    def run(self, argv: list[str]) -> int:
        """Call the Click adapter and return its shell exit status."""
        try:
            outcome = command.main(args=argv, prog_name="fx mtest", standalone_mode=False, obj=self)
            return int(outcome) if isinstance(outcome, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]}, help="""Manage authored mtest sources and their run-local evidence.

\b
WORKFLOW
  1. SETUP     Create one entry point for the selected language (no acceptance).
  2. EDIT      Modify authored sources in your editor.
  3. VALIDATE  Accept source fingerprints without running tools.
  4. RUN       Execute available native test runners.
  5. INSPECT   Read the latest summary and Evidence.

\b
QUICK START
  export FLEXSOC_WS="$PWD/runs/dev"
  fx mtest --setup --lang python
  fx mtest --validate
  fx mtest --run
  fx mtest --show --json
  fx mtest --report --open

\b
FILES / RESULTS
  Authored: RUN/dv/model/; summary: RUN/dv/model/results/summary.json
  HTML: RUN/dv/model/reports/index.html (no model execution).
  Evidence: RUN/.flexsoc/evidence/dv/model/

\b
LIMITATIONS / PREREQUISITES
  --force replaces only selected authored scaffold files.
  No implicit Spec/Trace/RTL execution or mandatory accepted Config.
  Model Tests require usable Model and test files, not accepted input Evidence.
  Helpers and scenarios are optional. A C Makefile can build MODEL_TEST_BINARY.
  --tool selects the .m interpreter; --timeout is per native invocation (seconds).
""")
@click.option("--setup", is_flag=True, help="Create missing scaffold files.")
@click.option("--lang", type=click.Choice(("python", "c", "octave", "matlab")), default=None, help="Scaffold language (setup only).")
@click.option("--force", "-f", is_flag=True, help="Replace authored scaffold files (setup only).")
@click.option("--validate", is_flag=True, help="Accept current authored files through Evidence.")
@click.option("--run", "execute", is_flag=True, help="Run available Python/C/Octave or MATLAB groups and publish latest results.")
@click.option("--tool", type=click.Choice(("octave", "matlab")), default=None, help="Native .m interpreter (run only; default Octave).")
@click.option("--timeout", type=click.IntRange(min=1), default=None, help="Seconds per native invocation (run only).")
@click.option("--summary", is_flag=True, help="Read compact status (default).")
@click.option("--show", is_flag=True, help="Read detailed status.")
@click.option("--report", is_flag=True, help="Generate an offline HTML review from existing results.")
@click.option("--open", "open_report", is_flag=True, help="Open the generated report in a browser.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory; overrides selection.")
@click.option("--json", "as_json", is_flag=True, help="Render one JSON object without ANSI codes.")
@click.pass_context
def command(ctx: click.Context, setup: bool, lang: str | None,
            force: bool, validate: bool, execute: bool, summary: bool, show: bool,
            ws: Path | None, as_json: bool, report: bool, open_report: bool,
            tool: str | None, timeout: int | None) -> None:
    """Construct one request, call the API once, and render the returned Result."""
    if sum((setup, validate, execute, summary, show, report)) > 1:
        raise click.UsageError("choose one of --setup, --validate, --run, --summary, --show, --report")
    if open_report and (not report or as_json):
        raise click.UsageError("--open requires --report without --json")
    if force and not setup:
        raise click.UsageError("--force requires --setup")
    if lang is not None and not setup:
        raise click.UsageError("--lang requires --setup")
    if (tool is not None or timeout is not None) and not execute:
        raise click.UsageError("--tool and --timeout require --run")
    action = "setup" if setup else "validate" if validate else "run" if execute else "show" if show else "report" if report else "summary"
    request = ModelTestsRequest(action=action, run_dir=ws,
                    lang=lang or "python", force=force, tool=tool or "octave", timeout_s=timeout)
    try:
        result = ctx.obj.api.execute(request)
        click.echo(ctx.obj.renderer.render(result, "show" if show else "summary", as_json))
        if open_report:
            # Browser launch belongs to the presentation layer, not the Task.
            import shutil
            from flexsoc.executors.process import ExecutionContext
            import webbrowser
            executable = shutil.which("wslview")
            if executable:
                ExecutionContext.current().processes.launch([executable, str(result.html_report)], start_new_session=True)
                click.echo("Browser launch requested.")
            elif not webbrowser.open(result.html_report.as_uri()):
                click.echo(f"No browser available. Open: {result.html_report}", err=True)
        if action == "run" and result.status != "PASS":
            raise click.exceptions.Exit(2)
    except (ValueError, FileNotFoundError, FileExistsError, OSError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
