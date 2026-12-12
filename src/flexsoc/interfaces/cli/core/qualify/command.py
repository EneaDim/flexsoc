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
            status = command.main(args=argv, prog_name="fx qualify", standalone_mode=False, obj=self)
            return status if isinstance(status, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Evaluate the selected L1–L4 contract and issue a SHA-256 sealed attestation.

\b
WORKFLOW
  1. RUN     Inspect existing Spec, Model, test and Trace evidence.
  2. INSPECT Read the saved decision; never rerun producers.

\b
QUICK START
  fx trace --run --level L1
  fx qualify --level L1 --itf axi_lite --run
  # After RTL tests:
  fx trace --run --level L2 --itf axi_lite
  fx qualify --level L2 --itf axi_lite --run
  fx qualify --show --level L2 --itf axi_lite
  # After post-SYN signoff:
  fx qualify --run --level L3 --itf tlul --test smoke
  # After post-IMPL signoff:
  fx qualify --run --level L4 --itf tlul --test smoke

\b
FILES / RESULTS
  RUN/.fx/qualification/<level>[/<interface>]/qualification.json and qualification.sha256
  L3 and L4 add the selected workload directory below the interface.

\b
LIMITATIONS / PREREQUISITES
  L2 requires current L1, RTL/CSR, Filelist/Graph, SDC, Lint, CDC/RDC,
  passing RTL tests/Trace, measured coverage and eligible CSR formal proofs.
  Authored IP proofs are optional and do not enter the L2 decision.
  L3 requires current synthesis and post-SYN signoff for one interface and workload.
  EQY may be absent; no equivalence claim is made without a passing proof.
  L3 does not establish L1/L2 or physical signoff.
  L4 requires the sealed physical artifacts, all checkpoints, zero routing
  DRC/overflow and current post-IMPL analyses with setup and hold PASS.
  L4 does not establish foundry DRC, LVS, antenna or other L5 signoff.
  Unselected interfaces are out of scope. Missing mandatory gates produce a FAILED
  decision (nonzero exit for --run); inspection of absent decisions reports NOT_RUN.
  The seal is not a digital signature.
""")
@click.option("--level", type=click.Choice(("L1", "L2", "L3", "L4"), case_sensitive=False), default="L1", help="Qualification policy level for this invocation (default L1).")
@click.option("--itf", type=click.Choice(("all", "reg_iface", "tlul", "axi_lite")), default="all", help="Release interface scope.")
@click.option("--test", default="smoke", help="L3/L4 workload (default: smoke).")
@click.option("--run", "produce", is_flag=True, help="Evaluate and attest the selected level.")
@click.option("--summary", is_flag=True, help="Read the last attestation (default).")
@click.option("--show", is_flag=True, help="Read detailed gate checks.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory (overrides selection).")
@click.option("--json", "as_json", is_flag=True, help="Return JSON without ANSI styling.")
@click.pass_context
def command(ctx: click.Context, level: str, itf: str, test: str, produce: bool, summary: bool,
            show: bool, ws: Path | None, as_json: bool) -> int:
    """Submit one typed qualification request and render the outcome."""
    if sum((produce, summary, show)) > 1:
        raise click.UsageError("choose one of --run, --summary, --show")
    action = "run" if produce else "show" if show else "summary"
    try:
        result = ctx.obj.api.execute(QualifyRequest(action, ws, level, itf, test))
        click.echo(ctx.obj.renderer.render(result, "show" if show else "summary", as_json))
        if produce and result.status != "QUALIFIED":
            # A recorded negative decision is a valid invocation, not a usage error.
            # Returning its exit status lets the shared resolver retain the selection.
            click.ClickException(f"{level} qualification gates failed; see reported issues").show(file=sys.stderr)
            return 1
        return 0
    except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
