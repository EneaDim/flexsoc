"""Click entrypoint for qualified directory release transfer."""
from __future__ import annotations
import json
import sys
from pathlib import Path
import click
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.api.core.package.api import PackageAPI
from flexsoc.tasks.core.package.package import PackageRequest
from flexsoc.interfaces.cli.core.package.rendering import PackageRenderer


class PackageCLI:
    """Own an API invocation and human/JSON presentation."""

    def __init__(self, api: PackageAPI | None = None):
        """Keep API and renderer dependencies."""
        self.api = api or PackageAPI()
        self.renderer = PackageRenderer()

    def run(self, argv: list[str]) -> int:
        """Invoke Click and return its exit code."""
        try:
            command.main(args=argv, prog_name="fx package", standalone_mode=False, obj=self)
            return 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Save compact qualified IP releases, load new runs or compact historical releases.

\b
WORKFLOW
  1. QUALIFY  fx qualify --level L1 --itf axi_lite --run
  2. SAVE     Publish the qualified run in a hardware IP library.
  3. LOAD     Verify and restore all artifacts into a new run; export FLEXSOC_WS.
  4. COMPACT  Convert a historical directory into a distinct library without requalification.

\b
QUICK START
  fx package --save
  fx package --load hw/ips/demo/1.0.0 --ws ./runs/restored
  export FLEXSOC_WS="$PWD/runs/restored"
  fx package --compact hw/ips/demo/1.0.0 --library ./compact_library

\b
FILES / RESULTS
  Library: hw/ips/<name>/<version>/ (scope is recorded in the manifest)
  Metadata: <release>/.fx/manifest.json
  Payload:  <release>/.fx/payload.zip (schema 3)

\b
LIMITATIONS / PREREQUISITES
  A current scoped attestation is required to save. Load checks every declared
  file and rejects unlisted files. Intact historical releases may load with
  qualification HISTORICAL; this does not grant current qualification.
  Load and compact do not inherit save scope or change shell context.
  Compact requires an explicit distinct library. Existing releases/runs are not replaced by default.
""")
@click.option("--level", type=click.Choice(("L1", "L2", "L3", "L4"), case_sensitive=False), help="Save level (default L1) or expected load level.")
@click.option("--itf", type=click.Choice(("all", "reg_iface", "tlul", "axi_lite")), help="Save scope (default all) or expected load scope.")
@click.option("--test", help="ASIC workload to save (default smoke) or expected load workload.")
@click.option("--save", is_flag=True, help="Save the active qualified run as a compact release.")
@click.option("--load", type=click.Path(path_type=Path), help="Load one qualified release directory.")
@click.option("--compact", type=click.Path(path_type=Path), help="Convert a schema-2 release to a distinct library.")
@click.option("--ws", type=click.Path(path_type=Path), help="Run to save or destination run to load.")
@click.option("--library", type=click.Path(path_type=Path), help="Hardware IP library root for --save or --compact.")
@click.option("--force", "-f", is_flag=True, help="Explicitly replace an existing verified library release (save only).")
@click.option("--json", "as_json", is_flag=True, help="Emit machine-readable JSON.")
@click.pass_context
def command(ctx: click.Context, level: str | None, itf: str | None, save: bool, load: Path | None, compact: Path | None, ws: Path | None,
            library: Path | None, force: bool, as_json: bool, test: str | None) -> None:
    """Construct one typed request and render exactly one Task result."""
    if sum((save, load is not None, compact is not None)) != 1:
        raise click.UsageError("choose --save, --load PATH or --compact PATH")
    if library is not None and load is not None:
        raise click.UsageError("--library is only valid with --save or --compact")
    if compact is not None and (library is None or ws is not None or level is not None or itf is not None or test is not None):
        raise click.UsageError("--compact requires --library and does not accept --ws, --level, --itf or --test")
    if force and not save:
        raise click.UsageError("--force is only valid with --save")
    try:
        result = ctx.obj.api.execute(PackageRequest("save" if save else "load" if load is not None else "compact",
                                                     ws, load if load is not None else compact, library, force, level, itf, test))
        click.echo(ctx.obj.renderer.render(result, as_json))
    except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
