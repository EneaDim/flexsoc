"""Click entry point for the pinned vendor importer."""

from __future__ import annotations

import sys
from pathlib import Path

from flexsoc.tasks.config.context import repository_root

import click

from flexsoc.api.vendor.api import VendorAPI
from flexsoc.interfaces.cli.help import FlowHelpCommand
from flexsoc.interfaces.cli.vendor.rendering import VendorRenderer
from flexsoc.tasks.vendor.vendor import VendorRequest


class VendorCLI:
    """Translate a vendor fetch option into one importer invocation."""

    def __init__(self, api: VendorAPI | None = None):
        """Own the API and output renderer."""
        self.api = api or VendorAPI()
        self.renderer = VendorRenderer()

    def run(self, argv: list[str]) -> int:
        """Invoke the public Click adapter."""
        try:
            status = command.main(args=argv, prog_name="fx vendor", standalone_mode=False, obj=self)
            return int(status) if isinstance(status, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command(cls=FlowHelpCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help="""Import one pinned dependency using the existing vendor tool.

\b
WORKFLOW
  1. FETCH     Import a dependency from its checked-in vendor manifest.

\b
QUICK START
  fx vendor --fetch lowrisc_ip

\b
FILES / RESULTS
  Inputs: vendor/NAME.vendor.hjson and NAME.lock.hjson
  Tool: vendor/opentitan_vendor/util/vendor.py
  Output: vendor/NAME directory, owned by the importer.

\b
LIMITATIONS / PREREQUISITES
  Never updates pins. Refuses an existing destination.
  TLGen and the bootstrap importer are checked-in content-pinned snapshots.
  The importer may access the network; help does not execute it.
""")
@click.option("--project-root", type=click.Path(path_type=Path), default=repository_root,
              help="Repository root containing vendor manifests.")
@click.option("--fetch", required=True, metavar="NAME", help="Import one locked vendor dependency.")
@click.option("--json", "as_json", is_flag=True, help="Emit uncolored JSON.")
@click.pass_context
def command(ctx: click.Context, project_root: Path, fetch: str, as_json: bool) -> None:
    """Validate CLI input and run one Vendor request."""
    try:
        request = VendorRequest(project_root, fetch)
        result = ctx.obj.api.execute(request)
        output = ctx.obj.renderer.render(result, as_json)
        returncode = result.returncode
    except (OSError, ValueError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(output)
    if returncode:
        raise click.exceptions.Exit(2)
