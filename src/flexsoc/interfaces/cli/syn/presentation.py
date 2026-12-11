"""Common CLI action selection and Result rendering for the ASIC stages."""
import json
import sys
from pathlib import Path

import click

from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES
from flexsoc.tasks.signoff.signoff import ANALYSES
from flexsoc.tasks.syn.common import ASICRequest


DESCRIPTIONS = {
    "syn": "Map the accepted RTL and SDC to a technology netlist, then repair electrical constraints.",
    "impl": "Place and route the recorded synthesis netlist using native ORFS checkpoints.",
    "signoff": "Analyze the mapped or implemented netlist: STA, power estimate, GLS, power analysis, fusion, EQY.",
}


def asic_command(name, api_type):
    """Declare the same explicit actions for all three native ASIC commands."""
    @click.command(name=name, cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
                   help=DESCRIPTIONS[name] + f" Example: fx {name} --setup --itf tlul" +
                   (" --stage post_syn" if name == "signoff" else "") + "; edit settings, --validate, then --run.")
    @click.option("--ws", type=click.Path(path_type=Path), help="Workspace path.")
    @click.option("--itf", "itf", type=click.Choice(IP_INTERFACES), default="reg_iface", show_default=True,
                  help="One RTL interface.")
    @click.option("--setup", is_flag=True, help="Create missing editable settings; preserve existing edits.")
    @click.option("--validate", is_flag=True, help="Validate and accept authored settings.")
    @click.option("--run", "produce", is_flag=True, help="Execute native tools with accepted prerequisites.")
    @click.option("--summary", is_flag=True, help="Read recorded outcome and freshness (default).")
    @click.option("--show", is_flag=True, help="Read detailed recorded metrics and artifact paths.")
    @click.option("--json", "as_json", is_flag=True, help="Emit structured JSON.")
    @click.pass_context
    def command(ctx, ws, itf, setup, validate, produce, summary, show, as_json, stage="post_syn", analysis="all"):
        """Construct the typed Request, invoke the API once and render its Result."""
        if sum((setup, validate, produce, summary, show)) > 1:
            raise click.UsageError("choose exactly one action")
        if analysis != "all" and (setup or validate):
            raise click.UsageError("--analysis selects execution or inspection, not settings acceptance")
        action = "setup" if setup else "validate" if validate else "run" if produce else "show" if show else "summary"
        try:
            result = api_type().execute(ASICRequest(action, ws, itf, stage, analysis))
        except (OSError, ValueError, RuntimeError) as exc:
            raise click.ClickException(str(exc)) from exc
        if as_json:
            click.echo(json.dumps(result.as_dict(), indent=2, sort_keys=True))
        else:
            click.echo(render_table(name.upper(), ("Field", "Value"), (
                ("Stage", result.stage), ("Status", result.status), ("Settings", result.settings),
                ("Authored freshness", result.authored), ("Result freshness", result.freshness),
                ("Result integrity", result.integrity), ("Reason", result.details.get("reason", "—")))))
            if name == "signoff" and result.details:
                click.echo(render_table("Analyses", ("Analysis", "Status", "Freshness", "Reason"),
                    ((key, item["status"], item["freshness"], item.get("reason", "—"))
                     for key, item in result.details.items())))
            if show:
                click.echo(json.dumps(result.details, indent=2, sort_keys=True))
            elif name != "signoff" and result.details.get("artifacts"):
                click.echo(render_table("Artifacts", ("Kind", "Path"), result.details["artifacts"].items()))
        if produce and result.status not in ("GENERATED", "COMPLETE"):
            ctx.exit(1)
    if name == "signoff":
        command.params.extend([click.Option(["--stage"], type=click.Choice(("post_syn", "post_impl")), required=True,
                                            help="Netlist abstraction to analyze."),
                               click.Option(["--analysis"], type=click.Choice(("all", *ANALYSES)), default="all",
                                            help="Select one analysis or all in the documented order; independent failures do not stop the remaining analyses.")])
    return command


class ASICCLI:
    """Adapt a concrete ASIC Click command to the root dispatch contract."""

    def run(self, argv: list[str]) -> int:
        """Preserve the Click exit status and diagnostics."""
        try:
            code = self.command.main(args=argv, prog_name=f"fx {self.command.name}", standalone_mode=False)
            return int(code) if isinstance(code, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code
