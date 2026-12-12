"""CLI for the authored HJSON and explicit RegGen lifecycle."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.api.design.rtl.csr.api import CSRAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.design.rtl.csr.rendering import CSRRenderer
from flexsoc.tasks.design.rtl.csr.csr import CSRRequest


class CSRCLI:
    """Own a CSR API and a renderer for one CLI invocation."""

    def __init__(self, api: CSRAPI | None = None):
        """Construct the API and renderer without touching the run."""
        self.api = api or CSRAPI()
        self.renderer = CSRRenderer()

    def run(self, argv: list[str]) -> int:
        """Invoke Click and return the shell status."""
        try:
            outcome = command.main(args=argv, prog_name="fx csr", standalone_mode=False, obj=self)
            return int(outcome) if isinstance(outcome, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]}, help="""Manage authored register HJSON and explicit RegGen outputs.

\b
WORKFLOW
  1. SETUP     Scaffold configured authored HJSON register banks.
  2. EDIT      Edit HJSON; base addresses are not stored in the register map.
  3. VALIDATE  Check HJSON structure and accept its fingerprints (no RegGen execution).
  4. GENERATE  Produce register RTL, C register headers and drivers, Markdown or SystemRDL.
  5. INSPECT   Read sources, generated artifacts and Evidence without writes.

\b
QUICK START
  fx csr --setup
  # Complete the authored register descriptions.
  fx csr --validate
  fx csr --rtl
  fx csr --sw
  fx csr --doc
  fx csr --export
  fx csr --py
  fx csr --show

\b
FILES / RESULTS
  Authored: RUN/design/rtl/csr/*.hjson
  Generated: RUN/design/rtl/csr/{rtl,sw,doc,rdl,py}/
  Evidence: RUN/.fx/evidence/design/rtl/csr/

\b
LIMITATIONS / PREREQUISITES
  Setup does not accept sources. Generation requires valid HJSON, not prior acceptance.
  Generation requires vendored OpenTitan RegGen and its dependencies.
  C/Python register access supports 32-bit maps; C uses a caller-supplied base.
  Acceptance and tool execution are different Evidence records.
""")
@click.option("--setup", is_flag=True, help="Create authored HJSON scaffold.")
@click.option("--validate", is_flag=True, help="Check and accept authored HJSON.")
@click.option("--rtl", is_flag=True, help="Generate register RTL.")
@click.option("--sw", is_flag=True, help="Generate C register headers and base-address-relative drivers.")
@click.option("--doc", is_flag=True, help="Generate register documentation.")
@click.option("--py", "python_driver", is_flag=True, help="Generate protocol-independent Python CSR map and driver.")
@click.option("--export", "export_rdl", is_flag=True, help="Generate SystemRDL.")
@click.option("--summary", is_flag=True, help="Read compact status (default).")
@click.option("--show", is_flag=True, help="Read source and output details.")
@click.option("--json", "as_json", is_flag=True, help="Output JSON.")
@click.option("--force", "-f", is_flag=True, help="Replace owned scaffold or generator outputs.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory; overrides selection.")
@click.pass_context
def command(ctx: click.Context, setup: bool, validate: bool, rtl: bool,
            sw: bool, doc: bool, python_driver: bool, export_rdl: bool, summary: bool, show: bool, as_json: bool,
            force: bool, ws: Path | None) -> None:
    """Validate CLI flags and execute exactly one CSR Request."""
    flags = {"setup": setup, "validate": validate, "rtl": rtl, "sw": sw,
             "doc": doc, "py": python_driver, "export": export_rdl, "summary": summary, "show": show}
    if sum(flags.values()) > 1:
        raise click.UsageError("select exactly one CSR operation")
    if force and not (setup or rtl or sw or doc or python_driver or export_rdl):
        raise click.UsageError("--force requires --setup or a generation operation")
    action = next((name for name, enabled in flags.items() if enabled), "summary")
    request = CSRRequest(action=action, run_dir=ws, force=force)
    try:
        result = ctx.obj.api.execute(request)
        click.echo(ctx.obj.renderer.render(result, "show" if show else "summary", as_json))
        if result.status in {"INVALID", "FAILED", "NOT_RUN", "MISSING"}:
            raise click.exceptions.Exit(1)
    except (ValueError, FileNotFoundError, FileExistsError, RuntimeError, OSError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
