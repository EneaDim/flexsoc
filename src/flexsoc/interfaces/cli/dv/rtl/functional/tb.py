"""CLI for authored Cocotb testbench structure."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES

from flexsoc.api.dv.rtl.functional.tb import TBAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.config.config import Workspace, repository_root
from flexsoc.tasks.dv.rtl.functional.tb import TBRequest


class TBCLI:
    """Route structural operations through one public API call."""

    @staticmethod
    @click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
                   help="Prepare and validate Cocotb testbench structure. No functional simulation.\n\n"
                   "WORKFLOW: SETUP -> EDIT -> VALIDATE -> SHOW.\n\n"
                   "QUICK START: fx config --itf reg_iface; fx flist --run; fx graph --run; fx tb --setup; "
                   "fx tb --validate.\n\n"
                   "FILES / RESULTS: editable SV wrapper, explicit Python assembly and Makefile under "
                   "dv/rtl/functional/interfaces/<itf>/tb/cocotb. Existing files are preserved.\n\n"
                   "LIMITATIONS / PREREQUISITES: "
                   "Setup of missing sources requires a current Graph with symbolic boundary and Config bindings. Validation requires a current Filelist and native Slang wrapper elaboration. No CSR map is copied. Use fx rtest for simulation.")
    @click.option("--ws", type=click.Path(path_type=Path), help="Workspace (default: selected).")
    @click.option("--project-root", type=click.Path(path_type=Path), default=repository_root, help="Repository root.")
    @click.option("--setup", is_flag=True, help="Create missing editable TB sources.")
    @click.option("--validate", is_flag=True, help="Elaborate the wrapper with Slang and accept sources.")
    @click.option("--summary", is_flag=True, help="Read structural acceptance (default).")
    @click.option("--show", is_flag=True, help="Read structural files and Evidence.")
    @click.option("--itf", type=click.Choice(RTL_INTERFACES), help="RTL interface.")
    @click.option("--period-ns", type=float, help="Fallback clock period for domains without Config period_ns.")
    @click.option("--plain", is_flag=True, help="Print plain text.")
    @click.option("--json", "as_json", is_flag=True, help="Print structured JSON.")
    def command(ws, project_root, setup, validate, summary, show, itf, period_ns, plain, as_json):
        """Resolve flags, create a Request, invoke the API and render the Result."""
        if sum((setup, validate, summary, show)) > 1:
            raise click.UsageError("select one TB operation")
        if plain and as_json:
            raise click.UsageError("--plain and --json are mutually exclusive")
        if period_ns is not None and not setup:
            raise click.UsageError("--period-ns requires --setup")
        if setup and period_ns is not None and not 0 < period_ns < float("inf"):
            raise click.UsageError("--period-ns must be positive and finite")
        action = "setup" if setup else "validate" if validate else "show" if show else "summary"
        interface = itf or ("all" if action in {"summary", "show"} else "reg_iface")
        try:
            workspace = Workspace(ws).root
            result = TBAPI().execute(TBRequest(project_root, workspace, action, interface, period_ns=period_ns))
        except (OSError, ValueError, RuntimeError, SyntaxError) as exc:
            raise click.ClickException(str(exc)) from exc
        if as_json:
            click.echo(json.dumps(result.as_dict(), indent=2, sort_keys=True))
            return
        rows = [("Result", result.status), ("Top", result.top), ("Interface", result.interface),
                ("Evidence", result.evidence_state), ("Root", result.root),
                *[(bus, state) for bus, state in result.interfaces],
                *[("Source", path) for path in result.outputs]]
        click.echo("\n".join(f"{k}: {v}" for k, v in rows) if plain else
                   render_table("TB Structure", ("Field", "Value"), rows))

    @classmethod
    def run(cls, argv: list[str]) -> int:
        """Return Click's status to the public dispatcher."""
        try:
            status = cls.command.main(args=argv, prog_name="fx tb", standalone_mode=False)
            return status if isinstance(status, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code
