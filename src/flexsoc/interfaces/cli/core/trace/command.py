"""Click adapter for persisted specification-to-test traceability."""
from __future__ import annotations

import json
import sys
from pathlib import Path
import click

from flexsoc.api.core.trace.api import TraceAPI
from flexsoc.tasks.core.trace.trace import TraceRequest
from flexsoc.interfaces.cli.core.trace.rendering import TraceRenderer
from flexsoc.interfaces.cli.help import FlowHelpCommand


class TraceCLI:
    """Own one Trace API and its presentation renderer."""

    def __init__(self, api: TraceAPI | None = None):
        """Keep the selected API and stage renderer."""
        self.api = api or TraceAPI()
        self.renderer = TraceRenderer()

    def run(self, argv: list[str]) -> int:
        """Execute the public Click entrypoint."""
        try:
            command.main(args=argv, prog_name="fx trace", standalone_mode=False, obj=self)
            return 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Relate authored specifications to observed Model and RTL Tests.

\b
WORKFLOW
  1. RUN      Build the trace snapshot from documents and test results.
  2. INSPECT  Read --summary or --show without regenerating anything.

\b
QUICK START
  fx trace --run --level L1
  fx trace --show --level L1
  # After RTL tests:
  fx trace --run --level L2 --itf reg_iface
  fx trace --show --level L2 --itf reg_iface

\b
FILES / RESULTS
  Report: RUN/.fx/trace/summary.json
  L2 report: RUN/.fx/trace/L2/<interface>/summary.json
  Evidence: RUN/.fx/evidence/trace/ or trace_l2/<interface>/

\b
LIMITATIONS / PREREQUISITES
  L1 links available Spec and Model Tests. L2 observes RTL independently and
  needs one physical interface (explicit or remembered); L1 ignores remembered interfaces.
  L1 displays only L1 model allocations; RTL references are optional.
  L2 displays L2 allocations and L1 items with RTL allocations.
  Global Spec and allocation diagnostics remain visible.
  Missing documents, invalid links and unavailable executions are reported as gaps.
  CLEAN means the snapshot is current, not that coverage is complete.
  Explicit L2 qualification_gates allocations are deferred to existing native gates.
  Trace does not execute tests or award qualification.
""")
@click.option("--run", "produce", is_flag=True, help="Build and record current trace links.")
@click.option("--summary", is_flag=True, help="Read the compact recorded trace state (default).")
@click.option("--show", is_flag=True, help="Show requirement links in the selected scope.")
@click.option("--level", type=click.Choice(("L1", "L2"), case_sensitive=False), default="L1", help="Trace scope (L1 is common).")
@click.option("--itf", type=click.Choice(("reg_iface", "tlul", "axi_lite")), help="Required for L2; one interface.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory (overrides selection).")
@click.option("--json", "as_json", is_flag=True, help="Print one JSON document.")
@click.pass_context
def command(ctx: click.Context, produce: bool, summary: bool, show: bool,
            ws: Path | None, as_json: bool, level: str, itf: str | None) -> None:
    """Construct one request, call the API once and render its result."""
    if sum((produce, summary, show)) > 1:
        raise click.UsageError("choose one of --run, --summary or --show")
    if (level == "L2") != (itf is not None):
        raise click.UsageError("--itf is required for L2 only")
    action = "run" if produce else "show" if show else "summary"
    try:
        result = ctx.obj.api.execute(TraceRequest(action, ws, level, itf))
        click.echo(ctx.obj.renderer.render(result, "show" if show else "summary", as_json))
    except (OSError, ValueError, KeyError, TypeError, SyntaxError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
