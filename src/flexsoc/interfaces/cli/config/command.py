"""Click adapter and presentation for minimal per-run configuration."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.api.config.api import ConfigAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.tasks.config.config import ConfigRequest
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES
from flexsoc.interfaces.cli.config.rendering import ConfigRenderer


class ConfigCLI:
    """Own one API invocation and human or JSON presentation."""

    def __init__(self, api: ConfigAPI | None = None):
        """Keep the API used to execute this stage once per command."""
        self.api = api or ConfigAPI()
        self.renderer = ConfigRenderer()

    def run(self, argv: list[str]) -> int:
        """Invoke the Click adapter with normal public exit-code semantics."""
        try:
            command.main(args=argv, prog_name="fx config", standalone_mode=False,
                         obj=self)
            return 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(
    name="config",
    cls=FlowHelpCommand,
    include_all=False,
    context_settings={"help_option_names": ["-h", "--help"]},
    help="""Create, select, update, validate and inspect one run configuration.

    \b
    WORKFLOW
      1. INIT      Create RUN/.fx/settings.json.
      2. CONTEXT   Enter the workspace; --ws overrides discovery; FLEXSOC_WS is a fallback.
      3. EDIT      Update options or edit the authored JSON file.
      4. VALIDATE  Accept the current JSON using shared Evidence.
      5. INSPECT   Read --summary or --show without writing.

    \b
    QUICK START
      fx config --init --name uart --ws workspace/runs/dev
      cd workspace/runs/dev
      fx config --validate
      # Later, during RTL design:
      fx config --clock main clk_i --reset main rst_ni low --period main 20
      fx config --validate
      fx config --itf reg_iface
      fx config --summary
      fx config --show --json

    \b
    FILES / RESULTS
      Config: RUN/.fx/settings.json
      Evidence: RUN/.fx/evidence/config/evidence.json (+ .sha256 seal)
      No RTL scaffold or technical producer.

    \b
    LIMITATIONS / PREREQUISITES
      Init and Package load do not change the calling shell. --select prints a validated absolute run path.
      Discovery recognizes .fx/settings.json. Select historical .flexsoc workspaces explicitly.
      Config contains name, version, project kind (ip or soc) and optional authored clock_domains.
      Select an arbitrary RTL entry with --core-file PATH --core-module MODULE.
      Hardware intent is optional until RTL design. Periods are in ns.
      --discover ITF reads a current Graph; it never runs Slang or accepts changes.
      SDC consumes Config intent and provides editable implementation constraints.
      Qualification level belongs to Trace, Qualify and Package, not Config.
      Runtime choices never accept Config Evidence. Explicit output choices can be remembered.
      Help and views without explicit changes never write technical files.
    """,
)
@click.option("--init", "initialize", is_flag=True, help="Create settings in the selected workspace or current directory; requires --name.")
@click.option("--force", "-f", is_flag=True, help="Replace existing settings with --init only.")
@click.option("--select", type=click.Path(path_type=Path), help="Validate and print an existing run path for shell assignment; --json returns the structured Result.")
@click.option("--validate", is_flag=True, help="Accept the current settings SHA-256 using Evidence.")
@click.option("--summary", is_flag=True, help="Display compact read-only status (default).")
@click.option("--show", is_flag=True, help="Display all saved settings and Evidence metadata.")
@click.option("--ws", type=click.Path(path_type=Path), help="Workspace path; overrides FLEXSOC_WS and directory discovery for this command.")
@click.option("--name", help="Project name (required at init; also updates the selected run).")
@click.option("--kind", "project_kind", type=click.Choice(["ip", "soc"]), help="Project kind, with --init only (default: ip).")
@click.option("--version", help="IP version (default effective value: 0.1.0).")
@click.option("--core-file", help="Authored .sv entry file relative to design/rtl/core (with --core-module).")
@click.option("--core-module", help="Authored integration module name (with --core-file).")
@click.option("--clock", "clocks", type=(str, str), multiple=True, metavar="DOMAIN PORT", help="Declare a clock domain (repeatable).")
@click.option("--reset", "resets", type=(str, str, click.Choice(("low", "high"))), multiple=True, metavar="DOMAIN PORT low|high", help="Associate a reset and polarity with a domain.")
@click.option("--period", "periods", type=(str, float), multiple=True, metavar="DOMAIN NS", help="Set a clock period in ns.")
@click.option("--async", "asynchronous", type=(str, str), multiple=True, metavar="DOMAIN DOMAIN", help="Declare two domains asynchronous.")
@click.option("--sync", "synchronous", type=(str, str), multiple=True, metavar="DOMAIN DOMAIN", help="Declare two domains synchronous.")
@click.option("--discover", type=click.Choice(RTL_INTERFACES), metavar="ITF", help="Add missing clock/reset candidates from a current Graph for review.")
@click.option("--json", "as_json", is_flag=True, help="Emit one uncolored JSON result.")
@click.option("--itf", type=click.Choice(("all", *RTL_INTERFACES)), help="Remember the shared interface scope.")
@click.option("--lang", type=click.Choice(("python", "c", "octave", "matlab")), help="Remember the shared Model/Model Tests setup language.")
@click.option("--project-root", type=click.Path(path_type=Path), help="Remember the FlexSoC repository root.")
@click.option("--options", is_flag=True, help="With --show, inspect workspace CLI preferences.")
@click.option("--unset-option", help="Forget a saved option (scope.option or unique option name).")
@click.option("--reset-options", is_flag=True, help="Forget all saved CLI preferences for this workspace.")
@click.pass_context
def command(ctx: click.Context, initialize: bool, force: bool, select: Path | None,
            validate: bool, summary: bool, show: bool, ws: Path | None,
            name: str | None, version: str | None, project_kind: str | None, core_file: str | None, core_module: str | None,
            as_json: bool, options: bool, unset_option: str | None, reset_options: bool,
            itf: str | None, lang: str | None, project_root: Path | None,
            clocks: tuple, resets: tuple, periods: tuple, asynchronous: tuple,
            synchronous: tuple, discover: str | None) -> None:
    """Translate Click inputs into one ConfigRequest and one API invocation."""
    hardware = bool(clocks or resets or periods or asynchronous or synchronous or discover)
    if hardware and (initialize or select is not None or validate or summary or show):
        raise click.UsageError("hardware edits require an existing workspace and a separate validation")
    runtime = {key: value for key, value in (("itf", itf), ("lang", lang),
               ("project_root", str(project_root.expanduser().resolve()) if project_root else None))
               if value is not None}
    if options or unset_option is not None or reset_options or runtime:
        if (sum((options, unset_option is not None, reset_options, bool(runtime))) != 1 or
                options != show or initialize or select is not None or validate or summary or force or name is not None
                or version is not None or project_kind is not None or core_file is not None or core_module is not None or hardware):
            raise click.UsageError("choose one runtime update, --show --options, --unset-option or --reset-options")
        action = ("options" if options else "reset-options" if reset_options else
                  "unset-option" if unset_option is not None else "runtime-update")
        request = ConfigRequest(action, ws, runtime_updates=runtime, option=unset_option)
        try:
            click.echo(ctx.obj.renderer.render(ctx.obj.api.execute(request), "show", as_json))
        except (ValueError, OSError) as exc:
            raise click.ClickException(str(exc)) from exc
        return
    modes = [enabled for enabled in (initialize, select is not None, validate, summary, show) if enabled]
    if len(modes) > 1:
        raise click.UsageError("choose only one of --init, --select, --validate, --summary, --show")
    if force and not initialize:
        raise click.UsageError("--force requires --init")
    if project_kind is not None and not initialize:
        raise click.UsageError("--kind requires --init")
    updates = {key: value for key, value in (("name", name), ("version", version), ("kind", project_kind)) if value is not None}
    if (core_file is None) != (core_module is None):
        raise click.UsageError("--core-file and --core-module must be specified together")
    if core_file is not None:
        updates["rtl_core"] = {"file": core_file, "module": core_module}
    if discover and (updates or clocks or resets or periods or asynchronous or synchronous):
        raise click.UsageError("review discovered candidates before explicit edits")
    if select is not None and ws is not None:
        raise click.UsageError("--select PATH and --ws cannot be combined")
    if (select is not None or validate or summary or show) and updates:
        raise click.UsageError("updates cannot be combined with selection, validation or reading")
    if initialize and name is None:
        raise click.UsageError("--init requires --name NAME")
    action = ("init" if initialize else "select" if select is not None else
              "validate" if validate else "update" if updates or hardware else "read")
    run_dir = select if select is not None else ws
    request = ConfigRequest(action, run_dir, updates, force, clocks=clocks, resets=resets,
                            periods=periods, asynchronous=asynchronous, synchronous=synchronous,
                            discover_interface=discover)
    try:
        result = ctx.obj.api.execute(request)
        if select is not None and not as_json:
            click.echo(str(result.run_dir))
        else:
            click.echo(ctx.obj.renderer.render(result, "show" if show or hardware else "summary", as_json))
    except (ValueError, FileNotFoundError, FileExistsError, OSError, KeyError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
