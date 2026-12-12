"""Public RTL lint CLI: select analyzers, dispatch once, render results."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.api.dv.rtl.lint.api import LintAPI
from flexsoc.interfaces.cli.review import ReviewCommand
from flexsoc.interfaces.cli.help import workflow_help
from flexsoc.interfaces.cli.dv.rtl.lint.rendering import render_lint
from flexsoc.tasks.config.context import Workspace, repository_root
from flexsoc.tasks.dv.rtl.lint.lint import LintRequest, TOOLS
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES


class LintCLI:
    """Expose the independent lint operations through Click."""

    @staticmethod
    @click.command(cls=ReviewCommand, review_stage="lint", help=workflow_help(
            'Run selected RTL linters or inspect their saved diagnostics.',
            'RUN → VALIDATE recorded evidence → SHOW / REPORT.',
            'fx lint --run --itf tlul --tool slang\nfx lint --validate --itf tlul --tool slang\nfx lint --view --itf tlul',
            'RUN/dv/rtl/lint/<itf>/<tool>/: diagnostics and native outputs.',
            'Requires a current filelist and selected native analyzer. HTML does not rerun analyzers; use --show for filtered results.'),
                   context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("--ws", type=click.Path(path_type=Path), help="Workspace (default: selected).")
    @click.option("--project-root", type=click.Path(path_type=Path), default=repository_root,
                  help="FlexSoC repository root.")
    @click.option("--run", "run_analysis", is_flag=True,
                  help="Run Slang -Weverything by default; use --tool to select another analyzer or all.")
    @click.option("--validate", is_flag=True, help="Validate and renew current tool Evidence; rerun stale analysis explicitly.")
    @click.option("--summary", is_flag=True, help="Show saved tool counts.")
    @click.option("--show", is_flag=True, help="Show complete diagnostics and source paths.")
    @click.option("--itf", type=click.Choice((*RTL_INTERFACES, "all")), default=None,
                  help="RTL interface (default: selected).")
    @click.option("--tool", type=click.Choice((*TOOLS, "all")), default=None,
                  help="Analyzer to run or display; --run defaults to slang.")
    @click.option("--priority", default="all", help="P0,P1,P2,P3 or all (views only).")
    @click.option("--owner", type=click.Choice(("all", "ip", "common")), default="all",
                  help="Source owner filter (views only).")
    @click.option("--json", "as_json", is_flag=True, help="Render JSON.")
    @click.option("--plain", is_flag=True, help="Disable ANSI styling.")
    def command(ws, project_root, run_analysis, validate, summary, show, itf, tool, priority, owner, as_json, plain):
        """Resolve one request, invoke the API once, and render the result."""
        if sum((run_analysis, validate, summary, show)) > 1:
            raise click.UsageError("select one lint operation")
        if run_analysis and (priority != "all" or owner != "all"):
            raise click.UsageError("--priority and --owner filter saved views, not tool runs")
        root = project_root.expanduser().resolve()
        try:
            workspace = Workspace(ws).root
        except (ValueError, FileNotFoundError) as exc:
            raise click.ClickException(str(exc)) from exc
        selected_tool = tool or ("slang" if run_analysis else "all")
        selected_itf = itf or "all"
        action = "run" if run_analysis else "validate" if validate else "show" if show else "summary"
        try:
            result = LintAPI().execute(
                LintRequest(root, workspace, action, selected_itf, selected_tool, priority, owner))
        except (OSError, ValueError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
            raise click.ClickException(str(exc)) from exc
        if as_json:
            click.echo(json.dumps(result.as_dict(), indent=2, sort_keys=True))
        else:
            click.echo(render_lint(result, show=show, plain=plain))
        if (run_analysis or validate) and any(item["status"] not in ("PASS", "NOT_RUN")
                                              for item in result.records):
            raise click.exceptions.Exit(1)

    @classmethod
    def run(cls, argv: list[str]) -> int:
        """Dispatch catalog inspection or the public lint command."""
        if argv and argv[0] == "catalog":
            from flexsoc.interfaces.cli.dv.rtl.lint.catalog import CatalogCLI
            return CatalogCLI.run(argv[1:])
        try:
            result = cls.command.main(args=argv, prog_name="fx lint", standalone_mode=False)
            return int(result) if isinstance(result, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code
