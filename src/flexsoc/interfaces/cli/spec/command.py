"""Click adapter for the authored Spec lifecycle."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.api.spec.api import SpecAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.spec.rendering import SpecRenderer
from flexsoc.tasks.spec.spec import SpecRequest


class SpecCLI:
    """Own one Spec API invocation and its independent renderer."""

    def __init__(self, api: SpecAPI | None = None):
        """Keep an executable Spec API and the renderer for its result."""
        self.api = api or SpecAPI()
        self.renderer = SpecRenderer()

    def run(self, argv: list[str]) -> int:
        """Invoke Click and return the public command exit code."""
        try:
            command.main(args=argv, prog_name="fx spec", standalone_mode=False, obj=self)
            return 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Scaffold, accept and inspect authored IP or SoC specifications.

\b
WORKFLOW
  1. SETUP     Create missing editable templates; never accept them.
  2. EDIT      Supply customer documents and author TDS, requirements and testplan.
  3. VALIDATE  Check structured documents and accept the current inventory.
  4. INSPECT   Read --summary or --show without writing.

\b
QUICK START
  export FLEXSOC_WS="$PWD/runs/dev"
  fx spec --setup
  fx spec --validate
  fx spec --show --json

\b
FILES / RESULTS
  Authored: RUN/spec/ (cds.md or cds/, tds.md, requirements.yaml, testplan.yaml, attachments)
  Evidence: RUN/.flexsoc/evidence/spec/evidence.json and evidence.sha256

\b
LIMITATIONS / PREREQUISITES
  Spec works without accepted Config, Model, or RTL.
  --force replaces only canonical template files, not attachments.
  Missing documents are gaps; malformed structured documents are not accepted.
  Spec acceptance is not engineering approval or semantic Trace validation.
""")
@click.option("--setup", is_flag=True, help="Create missing editable scaffold documents, without acceptance.")
@click.option("--force", "-f", is_flag=True, help="Replace canonical template files; only with --setup.")
@click.option("--validate", is_flag=True, help="Validate structure and accept the current authored inventory.")
@click.option("--summary", is_flag=True, help="Compact read-only state (default).")
@click.option("--show", is_flag=True, help="Detailed read-only paths, requirements, testpoints and diagnostics.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory (overrides selection).")
@click.option("--json", "as_json", is_flag=True, help="Emit one uncolored JSON document.")
@click.pass_context
def command(ctx: click.Context, setup: bool, force: bool,
            validate: bool, summary: bool, show: bool, ws: Path | None, as_json: bool) -> None:
    """Build one Request, call SpecAPI once, and render the Result."""
    if sum((setup, validate, summary, show)) > 1:
        raise click.UsageError("choose one of --setup, --validate, --summary, --show")
    if force and not setup:
        raise click.UsageError("--force requires --setup")
    action = "setup" if setup else "validate" if validate else "show" if show else "summary"
    request = SpecRequest(action=action, run_dir=ws, force=force)
    try:
        result = ctx.obj.api.execute(request)
        click.echo(ctx.obj.renderer.render(result, "show" if show else "summary", as_json))
        if validate and result.status == "INVALID":
            raise click.ClickException("Spec validation failed; see reported diagnostics")
    except (ValueError, FileNotFoundError, FileExistsError, OSError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
