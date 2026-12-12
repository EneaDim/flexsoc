"""Read-only Click command for independently recorded run Evidence."""

from __future__ import annotations

import sys
from pathlib import Path

import click

from flexsoc.tasks.config.context import Workspace
from flexsoc.api.core.evidence.api import EvidenceAPI
from flexsoc.interfaces.cli.core.evidence.rendering import EvidenceRenderer
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.tasks.core.evidence.evidence import EvidenceRequest


class EvidenceCLI:
    """Translate one CLI request and render the returned Evidence inventory."""

    def __init__(self, api: EvidenceAPI | None = None):
        """Keep the public API and an independent presentation object."""
        self.api = api or EvidenceAPI()
        self.renderer = EvidenceRenderer()

    def run(self, argv: list[str]) -> int:
        """Dispatch Click and return its public exit status."""
        try:
            command.main(args=argv, prog_name="fx evidence", standalone_mode=False, obj=self)
            return 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Inspect existing file fingerprints without running any stage.

\b
WORKFLOW
  1. VALIDATE  The owning stage accepts authored inputs.
  2. RUN       The owning producer records used inputs and produced files.
  3. INSPECT   This command reads existing stage evidence only.

\b
QUICK START
  export FLEXSOC_WS="$PWD/runs/dev"
  fx evidence
  fx evidence --summary   # compact grouped inventory, all non-clean records
  fx evidence --show      # full stage and file inventory
  fx evidence --show --json

\b
FILES / RESULTS
  Records: RUN/.fx/evidence/<stage>/evidence.json and evidence.sha256 seal.
  CLEAN means matching fingerprints, not technical PASS.
  STALE means changed, missing or newly discovered files.
  INVALID means an unsafe, malformed or unverified record; --show explains why.
  No stage output or evidence is created by this command.

\b
LIMITATIONS / PREREQUISITES
  Only discovered records and seals are listed; an unstarted stage is not listed.
  Missing required records are diagnosed by the owning stage or Qualification.
  No automatic acceptance, tool execution or upstream stage invocation.
""")
@click.option("--ws", type=click.Path(path_type=Path), help="Workspace directory (overrides automatic selection).")
@click.option("--summary", is_flag=True, help="Read grouped evidence counts and every non-clean record (default).")
@click.option("--show", is_flag=True, help="Read fingerprints, changed files and invalid-record reasons.")
@click.option("--json", "as_json", is_flag=True, help="Emit one uncolored JSON document.")
@click.pass_context
def command(ctx: click.Context, ws: Path | None, summary: bool, show: bool, as_json: bool) -> None:
    """Build one read-only request using the selected run when needed."""
    if summary and show:
        raise click.UsageError("choose only one of --summary and --show")
    try:
        ws = Workspace(ws).root
        click.echo(ctx.obj.renderer.render(ctx.obj.api.execute(EvidenceRequest(ws)), "show" if show else "summary", as_json))
    except (ValueError, OSError) as exc:
        raise click.ClickException(str(exc)) from exc
