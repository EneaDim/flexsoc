"""Click entrypoint for scoped qualification and read-only inspection."""
from __future__ import annotations
import json
import sys
from pathlib import Path
import click
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.api.core.qualify.api import QualifyAPI
from flexsoc.tasks.core.qualify.qualify import QualifyRequest
from flexsoc.interfaces.cli.core.qualify.rendering import QualifyRenderer


class QualifyCLI:
    """Translate one CLI request into one qualification Task."""

    def __init__(self, api: QualifyAPI | None = None):
        """Keep the API and report renderer for this invocation."""
        self.api = api or QualifyAPI()
        self.renderer = QualifyRenderer()

    def run(self, argv: list[str]) -> int:
        """Invoke Click and preserve a nonzero failure status."""
        try:
            command.main(args=argv, prog_name="fx qualify", standalone_mode=False, obj=self)
            return 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Evaluate the selected L1 or L2 contract and issue a SHA-256 sealed attestation.

\b
WORKFLOW
  1. RUN     Inspect existing Spec, Model, test and Trace evidence.
  2. INSPECT Read the saved decision; never rerun producers.

\b
QUICK START
  fx trace --run
  fx qualify --level L1 --itf axi_lite --run
  # After RTL tests:
  fx trace --run --level L2 --itf axi_lite
  fx qualify --level L2 --itf axi_lite --run
  fx qualify --show

\b
FILES / RESULTS
  RUN/.flexsoc/qualification/<level>[/<interface>]/qualification.json and qualification.sha256

\b
LIMITATIONS / PREREQUISITES
  L2 requires current L1, RTL/CSR, Filelist/Graph, SDC, Lint, CDC/RDC,
  passing RTL tests/Trace, measured coverage and eligible CSR formal proofs.
  Authored IP proofs are optional and do not enter the L2 decision.
  Unselected interfaces are out of scope. Missing mandatory gates produce a FAILED
  decision (nonzero exit for --run); inspection of absent decisions reports NOT_RUN.
  The seal is not a digital signature.
""")
@click.option("--level", type=click.Choice(("L1", "L2"), case_sensitive=False), default="L1", help="Qualification policy level.")
@click.option("--itf", type=click.Choice(("all", "reg_iface", "tlul", "axi_lite")), default="all", help="Release interface scope.")
@click.option("--run", "produce", is_flag=True, help="Evaluate and attest the selected level.")
@click.option("--summary", is_flag=True, help="Read the last attestation (default).")
@click.option("--show", is_flag=True, help="Read detailed gate checks.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory (overrides selection).")
@click.option("--json", "as_json", is_flag=True, help="Return JSON without ANSI styling.")
@click.pass_context
def command(ctx: click.Context, level: str, itf: str, produce: bool, summary: bool,
            show: bool, ws: Path | None, as_json: bool) -> None:
    """Submit one typed qualification request and render the outcome."""
    if sum((produce, summary, show)) > 1:
        raise click.UsageError("choose one of --run, --summary, --show")
    action = "run" if produce else "show" if show else "summary"
    try:
        result = ctx.obj.api.execute(QualifyRequest(action, ws, level, itf))
        click.echo(ctx.obj.renderer.render(result, "show" if show else "summary", as_json))
        if produce and result.status != "QUALIFIED":
            raise click.ClickException(f"{level} qualification gates failed; see reported issues")
    except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
