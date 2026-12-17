"""RTL functional coverage CLI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES

from flexsoc.interfaces.cli.help import FlowHelpCommand, workflow_help

from flexsoc.api.dv.rtl.functional.coverage import CoverageAPI
from flexsoc.interfaces.cli.output import render_table, render_metric_table, format_bytes
from flexsoc.tasks.config.config import Workspace, repository_root
from flexsoc.tasks.dv.rtl.functional.coverage import CoverageRequest


class CoverageCLI:
    """Expose Verilator RTL coverage alongside fx tb and fx rtest."""

    @staticmethod
    @click.command(cls=FlowHelpCommand, help=workflow_help(
            'Aggregate Verilator coverage already produced by RTL simulations.',
            'Run instrumented RTL tests; aggregate, validate and inspect measured coverage.',
            'fx rtest --run --itf tlul --test smoke --coverage\nfx coverage --run --itf tlul\nfx coverage --validate --itf tlul\nfx coverage --show --itf tlul',
            'Recorded instrumented RTL coverage and the interface-specific coverage aggregate.',
            'Requires existing native coverage data. No implicit RTL simulation; no inferred coverage for missing results.'), context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("--ws", type=click.Path(path_type=Path), help='Workspace to use (default: selected workspace).')
    @click.option("--project-root", type=click.Path(path_type=Path), default=repository_root, help='FlexSoC repository root (default: enclosing checkout or current directory).')
    @click.option("--run", is_flag=True, help='Merge recorded Verilator coverage databases; do not run simulations.')
    @click.option("--summary", is_flag=True, help='Show the recorded summary (default).')
    @click.option("--show", is_flag=True, help='Show saved details without rerunning the producer.')
    @click.option("--validate", is_flag=True, help='Validate and renew current Coverage Evidence without executing tools.')
    @click.option("--debug", is_flag=True, help="Show file and point details.")
    @click.option("--type", "kind", help="Filter debug coverage points by measured Verilator type.")
    @click.option("--scope", type=click.Choice(("dut", "tb", "other", "all")), default="dut", help='Filter the displayed coverage metric scope.')
    @click.option("--uncovered/--no-uncovered", default=False, help="Show only uncovered debug points.")
    @click.option("--itf", type=click.Choice(RTL_INTERFACES), help='Select the RTL interface (reg_iface, tlul, axi_lite, axi).')
    @click.option("--json", "as_json", is_flag=True, help='Print the result as JSON.')
    def command(ws, project_root, run, summary, show, validate, debug, kind, scope, uncovered, itf, as_json):
        """Aggregate recorded RTL Tests coverage or inspect measured points."""
        if sum((run, summary, show, validate)) > 1:
            raise click.UsageError("select one coverage operation")
        if (kind or uncovered or scope != "dut") and not debug:
            raise click.UsageError("--type, --scope and --uncovered require --debug")
        root = project_root.resolve()
        action = "run" if run else "validate" if validate else "show" if show else "summary"
        interface = itf or "reg_iface"
        try:
            workspace = Workspace(ws).root
            result = CoverageAPI().execute(
                CoverageRequest(root, workspace, action, interface, scope=scope, kind=kind, uncovered_only=uncovered))
        except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
            raise click.ClickException(str(exc)) from exc
        data = result.summary
        points = [p for p in data.get("points", [])
                  if (scope == "all" or p.get("scope") == scope)
                  and (kind is None or p.get("type") == kind)
                  and (not uncovered or not p.get("hits"))]
        if as_json:
            click.echo(json.dumps(data, indent=2, sort_keys=True))
        elif not validate:
            # The default view renders the measured summary recorded at --run.
            # Recount points only when a debug filter changes the selection.
            if debug:
                from flexsoc.tasks.dv.rtl.functional.coverage import Coverage
                selected = [p for p in data.get("points", [])
                            if (scope == "all" or p.get("scope") == scope)
                            and (kind is None or p.get("type") == kind)]
                totals = Coverage._counts(selected)
                by_type = {name: Coverage._counts([p for p in selected if p["type"] == name])
                           for name in sorted({p["type"] for p in selected})}
            else:
                totals = data["total"]
                by_type = data["types"]
            rows = [(name, item["hit"], item["total"], item["percent"])
                    for name, item in sorted(by_type.items())]
            rows.append(("TOTAL", totals["hit"], totals["total"], totals["percent"]))
            click.echo(render_metric_table(f"Verilator RTL coverage · {interface} · {scope}", rows))
            if debug:
                grouped = {name: [p for p in points if p["file"] == name]
                           for name in sorted({p["file"] for p in points})}
                files = [(name, value["hit"], value["total"],
                          f'{value["percent"]:.2f}%' if value["percent"] is not None else "—")
                         for name, group in grouped.items()
                         for value in [Coverage._counts(group)]]
                click.echo(render_table("RTL source coverage", ("File", "Hit", "Total", "Coverage"), files))
                missed = [(p["file"], p["line"], p["type"]) for p in points if not p["hits"]]
                if missed:
                    click.echo(render_table("Uncovered points", ("File", "Line", "Type"), missed))
        if not as_json:
            metrics = data.get("metrics", {})
            status_rows = [
                ("Aggregation result", data.get("result", data.get("status", "UNKNOWN"))),
                ("Freshness", data.get("freshness", "CLEAN")),
                ("Integrity", data.get("integrity", result.status)),
                ("Closure", "Not assessed (no coverage target)"),
                ("Merged scenarios", len(data["scenarios"])),
            ]
            if data.get("other_total", {}).get("total"):
                status_rows.append(("Unclassified points", data["other_total"]["total"]))
            if metrics:
                status_rows.extend([
                    ("Elapsed", f'{metrics["execution_seconds"]:.3f} s'),
                    ("Results size", format_bytes(metrics.get("results_bytes"))),
                    ("Input database size", format_bytes(metrics.get("database_bytes")))])
            if data.get("reason"):
                status_rows.extend([("Reason", data["reason"]), ("Log", data.get("log", "—"))])
            click.echo(render_table(f"Coverage {'validation' if validate else 'summary'} · {interface}",
                                    ("Field", "Value"), status_rows))
            if show or debug:
                click.echo(render_table("Included coverage databases", ("Scenario",),
                                        [(name,) for name in data["scenarios"]]))
                if data.get("skipped_stale_scenarios"):
                    click.echo(render_table("Excluded stale scenarios", ("Scenario", "Status"),
                                            [(name, "STALE") for name in data["skipped_stale_scenarios"]]))
        if result.status != "VERIFIED":
            raise click.exceptions.Exit(1)

    @classmethod
    def run(cls, argv: list[str]) -> int:
        """Return the Click status to the public dispatcher."""
        try:
            result = cls.command.main(args=argv, prog_name="fx coverage", standalone_mode=False)
            return result if isinstance(result, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code
