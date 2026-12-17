"""Public CLI for independent RDC screening."""
import json
import re
import sys
from pathlib import Path

from flexsoc.tasks.config.context import repository_root
import click
from flexsoc.api.dv.rtl.rdc.api import RdcAPI
from flexsoc.tasks.dv.rtl.rdc.rdc import RdcRequest
from flexsoc.interfaces.cli.review import ReviewCommand
from flexsoc.interfaces.cli.help import workflow_help
from flexsoc.interfaces.cli.dv.rtl.crossing_output import render_screening
from flexsoc.tasks.dv.rtl.crossing.encoding import pack_document
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES


class RdcCLI:
    """Submit one request and render its recorded result."""

    def run(self, argv: list[str]) -> int:
        """Return the Click exit status."""
        if "--docs" in argv and "--isolated" not in argv:
            argv = [*argv, "--isolated"]
        try:
            return int(command.main(args=argv, prog_name="fx rdc", standalone_mode=False) or 0)
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=ReviewCommand, review_stage="rdc", context_settings={"help_option_names": ["-h", "--help"]},
               help=workflow_help(
                   'Screen RDC using the persisted Slang graph.',
                   'RUN structural checks → VALIDATE → REVIEW findings → SHOW / REPORT.',
                   'fx rdc --run --itf tlul\nfx rdc --validate --itf tlul\nfx rdc --view --itf tlul',
                   'RUN/dv/rtl/rdc/<itf>/: summary.json, rdc.rpt, explicit reviews.json.',
                   'Requires current Graph and Filelist. Structural screening is not a proof; reviews require explicit justification.'),
               epilog="Examples: fx rdc --docs; fx rdc --debug RDC-009; fx rdc --accept RDC-009-F001 -m 'Engineering justification'.")
@click.option("--ws", type=click.Path(path_type=Path))
@click.option("--project-root", type=click.Path(path_type=Path), default=repository_root)
@click.option("--itf", type=click.Choice(RTL_INTERFACES), default="reg_iface")
@click.option("--run", "produce", is_flag=True, help="Execute supported structural checks.")
@click.option("--sdc", type=click.Path(path_type=Path),
              help="With --run: explicit SDC path inside the selected workspace (relative to its root).")
@click.option("--validate", is_flag=True, help="Validate and renew current recorded Evidence; rerun stale analysis explicitly.")
@click.option("--summary", is_flag=True, help="Summarize recorded checks (default).")
@click.option("--show", is_flag=True, help="Show rule inventory and bounded finding previews.")
@click.option("--debug", metavar="ID", help="Inspect one rule, finding, crossing or review target.")
@click.option("--docs", is_flag=True, help="Explain supported rules; optionally filter with --debug RULE.")
@click.option("--accept", metavar="ID|all", help="Accept eligible reviews for a finding, rule or all current targets.")
@click.option("--revoke", metavar="ID|all", help="Reopen accepted reviews for a finding, rule or all current targets.")
@click.option("-m", "--message", help="Required engineering justification for a decision.")
@click.option("--reviewer", help="Responsible reviewer (default: local account).")
@click.option("--reference", help="Optional supporting verification reference.")
@click.option("--require-closed/--no-require-closed", default=False, help="With --summary: exit nonzero unless engineering closure is complete.")
@click.option("--json", "as_json", is_flag=True, help="Return the structured result, including the complete reference-encoded technical report.")
def command(ws, project_root, itf, produce, sdc, validate, summary, show, debug, docs, accept, revoke,
            message, reviewer, reference, require_closed, as_json):
    """Construct one request and render its structured result."""
    actions = [name for name, enabled in (("run", produce), ("validate", validate), ("summary", summary),
              ("show", show), ("debug", debug is not None and not docs), ("docs", docs), ("accept", accept is not None),
              ("revoke", revoke is not None)) if enabled]
    if len(actions) > 1:
        raise click.UsageError("select one action (only --docs --debug RULE may be combined)")
    action = actions[0] if actions else "summary"
    if sdc is not None and action != "run":
        raise click.UsageError("--sdc requires --run")
    selector = next((value for value in (accept, revoke, debug) if value is not None), None)
    decision = action in {"accept", "revoke"}
    if decision and (not message or not message.strip()):
        raise click.UsageError("a decision requires -m/--message")
    if not decision and any(value is not None for value in (message, reviewer, reference)):
        raise click.UsageError("decision metadata requires --accept or --revoke")
    if require_closed and action != "summary":
        raise click.UsageError("--require-closed requires summary")
    if selector is not None:
        pattern = r"RDC-(?:00[1-9]|01[0-8])"
        if action == "docs":
            valid = re.fullmatch(pattern, selector)
        else:
            prefix = r"(?:(?:assessment|obligations|coverage):)?"
            valid = re.fullmatch(prefix + rf"(?:{pattern}(?:-F[0-9]+)?|RDC-X[0-9]+|ANALYSIS|all)", selector)
        if not valid or (action == "debug" and selector.endswith("all")):
            raise click.UsageError("invalid rule, finding, crossing or review target ID")
    try:
        data = RdcAPI().execute(RdcRequest(action, ws, itf, project_root, selector,
            message or "", reviewer or "", reference or "", sdc=sdc)).as_dict()
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        raise click.ClickException(str(exc)) from exc
    if as_json:
        # Write the full result without building one potentially multi-GB string.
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
    if require_closed and data["review"]["status"] not in {"PASS", "PASS_REVIEWED"}:
        raise click.exceptions.Exit(1)
