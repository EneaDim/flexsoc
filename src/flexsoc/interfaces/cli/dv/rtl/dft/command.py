"""CLI adapter for independent pre-scan RTL DFT screening."""

import json
from pathlib import Path
import sys

import click

from flexsoc.api.dv.rtl.dft.api import DftAPI
from flexsoc.interfaces.cli.dv.rtl.crossing_output import render_screening
from flexsoc.interfaces.cli.help import FlowHelpCommand, workflow_help
from flexsoc.tasks.config.context import repository_root
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES
from flexsoc.tasks.dv.rtl.crossing.encoding import pack_document
from flexsoc.tasks.dv.rtl.dft.dft import DftRequest


class DftCLI:
    """Invoke the DFT Click command and preserve its exit status."""

    def run(self, argv: list[str]) -> int:
        """Return usage or technical failure without suppressing diagnostics."""
        if "--docs" in argv and "--isolated" not in argv:
            argv = [*argv, "--isolated"]
        try:
            return int(command.main(args=argv, prog_name="fx dft", standalone_mode=False) or 0)
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, include_all=False,
               context_settings={"help_option_names": ["-h", "--help"]},
               help=workflow_help(
                   "Screen pre-scan shift-mode RTL testability using the saved Slang Graph.",
                   "RUN → VALIDATE → SHOW; review eligible findings explicitly.",
                   "fx dft --run --sdc shift/top.sdc\nfx dft --show\nfx dft --docs",
                   "RUN/dv/rtl/dft/<itf>/: summary.json, dft.rpt, reviews.json (if authored).",
                   "Requires a clean Graph. Supply scan-shift SDC for mode assumptions. "
                   "No scan insertion, fault coverage, ATPG or DFT signoff."))
@click.option("--ws", type=click.Path(path_type=Path))
@click.option("--project-root", type=click.Path(path_type=Path), default=repository_root)
@click.option("--itf", type=click.Choice(RTL_INTERFACES), default="reg_iface")
@click.option("--run", "produce", is_flag=True, help="Execute pre-scan checks.")
@click.option("--sdc", type=click.Path(path_type=Path), help="Explicit workspace-local scan-shift SDC (run only).")
@click.option("--validate", is_flag=True, help="Revalidate a current recorded result.")
@click.option("--summary", is_flag=True, help="Inspect recorded status (default).")
@click.option("--show", is_flag=True, help="Show recorded rules and findings.")
@click.option("--debug", metavar="ID", help="Inspect a recorded rule or finding.")
@click.option("--docs", is_flag=True, help="Describe the supported rule catalog.")
@click.option("--accept", metavar="ID|all", help="Accept eligible engineering review targets.")
@click.option("--revoke", metavar="ID|all", help="Reopen eligible review targets.")
@click.option("-m", "--message", help="Required justification for a review decision.")
@click.option("--reviewer", help="Responsible engineer.")
@click.option("--reference", help="Supporting verification reference.")
@click.option("--json", "as_json", is_flag=True, help="Emit the structured result.")
def command(ws, project_root, itf, produce, sdc, validate, summary, show, debug, docs,
            accept, revoke, message, reviewer, reference, as_json):
    """Resolve one action, execute one API call and render its actual result."""
    actions = [name for name, enabled in (("run", produce), ("validate", validate),
               ("summary", summary), ("show", show), ("debug", debug is not None), ("docs", docs),
               ("accept", accept is not None), ("revoke", revoke is not None)) if enabled]
    if len(actions) > 1:
        raise click.UsageError("select one DFT action")
    action = actions[0] if actions else "summary"
    if sdc is not None and action != "run":
        raise click.UsageError("--sdc requires --run")
    decision = action in {"accept", "revoke"}
    if decision and not (message and message.strip()):
        raise click.UsageError("a decision requires -m/--message")
    if not decision and any(value is not None for value in (message, reviewer, reference)):
        raise click.UsageError("decision metadata requires --accept or --revoke")
    selector = next((value for value in (accept, revoke, debug) if value is not None), None)
    try:
        data = DftAPI().execute(DftRequest(action, ws, itf, project_root, sdc,
                                    selector,
                                    message or "", reviewer or "", reference or "")).as_dict()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        raise click.ClickException(str(exc)) from exc
    if as_json:
        json.dump(pack_document(data), click.get_text_stream("stdout"), separators=(",", ":"))
        click.echo()
    else:
        render_screening(data, action, selector=selector)
    if action in {"run", "validate"} and (data["freshness"] != "CLEAN"
            or data["integrity"] != "VERIFIED" or data["technical_status"] == "NOT_RUN"):
        raise click.exceptions.Exit(1)
    if action == "run" and data["technical_status"] == "FAIL":
        raise click.exceptions.Exit(1)
    if decision and (data["review"]["ledger_state"] != "VERIFIED" or not data["review"]["snapshot"]):
        raise click.exceptions.Exit(1)
