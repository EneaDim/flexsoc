"""CLI for generated, editable SDC from a saved RTL Graph."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from flexsoc.tasks.config.context import repository_root

import click

from flexsoc.api.design.rtl.sdc.api import SdcAPI
from flexsoc.interfaces.cli.review import ReviewCommand
from flexsoc.interfaces.cli.help import workflow_help
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.design.rtl.sdc import SdcRequest
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES


class SdcCLI:
    """Use one API and present its Result without modifying the workspace."""

    def __init__(self, api: SdcAPI | None = None):
        """Retain an optional API for the public command."""
        self.api = api or SdcAPI()

    def run(self, argv: list[str]) -> int:
        """Run one Click operation, returning its real exit code."""
        try:
            code = command.main(args=argv, prog_name="fx sdc", standalone_mode=False, obj=self)
            return int(code) if isinstance(code, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=ReviewCommand, review_stage="sdc", context_settings={"help_option_names": ["-h", "--help"]},
               help=workflow_help(
                   'Generate per-interface SDC from a clean Graph; accept user edits through Evidence.',
                   'RUN → REVIEW/EDIT → VALIDATE → SHOW / REPORT.',
                   'fx sdc --run --itf tlul\nfx sdc --validate --itf tlul\nfx sdc --view --itf tlul',
                   'RUN/design/rtl/interfaces/<itf>/sdc/: <top>.sdc, results/summary.json.',
                   'Requires current Graph and Config. Review clock, reset and I/O intent before acceptance; no implicit STA.'))
@click.option("--ws", type=click.Path(path_type=Path), help="Run directory; defaults to selected run.")
@click.option("--project-root", type=click.Path(path_type=Path), default=repository_root,
              help="Repository root containing RTL dependencies.")
@click.option("--validate", is_flag=True, help="Accept the current generated/edited SDC through Evidence.")
@click.option("--run", "produce", is_flag=True, help="Generate SDC from the existing Graph and Config; save report.")
@click.option("--summary", is_flag=True, help="Read compact persisted status (default).")
@click.option("--show", is_flag=True, help="Read detailed clock and diagnostic state.")
@click.option("--itf", type=click.Choice(RTL_INTERFACES), default="reg_iface",
              help="Selected RTL bus interface.")
@click.option("--force", is_flag=True, help="Explicitly replace an existing generated/edited SDC during --run.")
@click.option("--json", "as_json", is_flag=True, help="Emit structured JSON.")
@click.pass_context
def command(ctx: click.Context, ws: Path | None, project_root: Path,
            validate: bool, produce: bool, summary: bool, show: bool,
            itf: str, force: bool, as_json: bool) -> int | None:
    """Create one SdcRequest and print the single API result."""
    if sum((validate, produce, summary, show)) > 1:
        raise click.UsageError("choose only one SDC action")
    if force and not produce:
        raise click.UsageError("--force requires --run")
    action = ("validate" if validate else "run" if produce
              else "show" if show else "summary")
    try:
        result = ctx.obj.api.execute(SdcRequest(action, ws, itf, force, project_root))
    except (OSError, ValueError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
    if as_json:
        click.echo(json.dumps(result.as_dict(), indent=2, sort_keys=True))
    else:
        click.echo(render_table("RTL SDC", ("Field", "Value"), (
            ("Interface", result.interface), ("Top", result.top),
            ("Result" if result.status in {"GENERATED", "PARTIAL", "FAIL", "NOT_RUN"} else "Action", result.status),
            ("Scope", result.scope),
            ("Authored Evidence", result.authored_evidence),
            ("Execution Evidence", result.execution_evidence),
            ("Clocks", len(result.clocks)),
            ("Errors", sum(i["severity"] == "ERROR" for i in result.issues)),
            ("Warnings", sum(i["severity"] == "WARNING" for i in result.issues)),
            ("SDC", result.constraints), ("Report", result.report))))
        if show and result.clocks:
            click.echo(render_table("Clocks", ("Domain", "Port", "Period ns", "Reset"),
                                    ((c["name"], c["port"], c["period_ns"], c.get("reset"))
                                     for c in result.clocks)))
        if (show or result.status == "FAIL") and result.issues:
            click.echo(render_table("SDC diagnostics", ("Severity", "Code", "Message"),
                                    ((i["severity"], i["code"], i["message"])
                                     for i in result.issues)))
    if produce and result.status not in {"GENERATED", "PARTIAL"}:
        return 1
