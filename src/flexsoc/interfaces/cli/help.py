"""Readable Click help shared by FlexSoC commands.

Only the help renderer is customized: parsing, command execution and exit
codes remain Click's responsibility. Output is colored on a terminal and
plain text when redirected or when NO_COLOR is set.
"""

from __future__ import annotations

import re

import click


from flexsoc.interfaces.cli.output import ORANGE_RGB as ORANGE, BLUE_RGB as BLUE


def workflow_help(description: str, workflow: str, quick_start: str, files: str, limits: str) -> str:
    """Compose stage-authored help without changing the Click option contract."""
    sections = (("WORKFLOW", workflow), ("QUICK START", quick_start),
                ("FILES / RESULTS", files), ("LIMITATIONS / PREREQUISITES", limits))
    return description + "".join("\n\n\b\n" + heading + "\n" + "\n".join(
        "  " + line for line in body.splitlines()) for heading, body in sections)


class StructuredHelpCommand(click.Command):
    """Render the common FlexSoC help without adding operational preferences."""

    def format_help_text(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        """Color authored section headings while retaining Click paragraph formatting."""
        scratch = click.HelpFormatter(width=formatter.width)
        super().format_help_text(ctx, scratch)
        headings = r"WORKFLOW|QUICK START|FILES / RESULTS|LIMITATIONS / PREREQUISITES|LIMITATIONS|CHECKS"
        formatter.write(re.sub(rf"(?m)^(\s*)({headings})(?=:|$)",
                               lambda match: match[1] + click.style(match[2], fg=ORANGE, bold=True),
                               scratch.getvalue()))

    def format_usage(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        """Highlight the command invocation, preserving Click's usage text."""
        formatter.write_usage(ctx.command_path, " ".join(self.collect_usage_pieces(ctx)), prefix=click.style("USAGE: ", fg=ORANGE, bold=True))

    def format_options(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        """Show actions before filters, output choices and workspace settings."""
        groups: dict[str, list[tuple[str, str]]] = {
            "PRODUCTION  ·  creates or updates artifacts": [],
            "VALIDATION  ·  accepts authored inputs or verifies recorded results": [],
            "READING  ·  no implicit execution": [],
            "SELECTION  ·  scope and filters": [],
            "OUTPUT AND SUPPORT": [],
        }
        config_groups = {
            "PROJECT": {"initialize", "name", "version", "project_kind", "force"},
            "WORKSPACE": {"ws", "select", "project_root"},
            "HARDWARE": {"clocks", "resets", "periods", "asynchronous", "synchronous",
                         "discover", "core_file", "core_module"},
            "VALIDATION AND INSPECTION": {"validate", "summary", "show"},
            "CLI PREFERENCES": {"itf", "lang", "options", "unset_option", "reset_options"},
            "OUTPUT AND SUPPORT": set(),
        } if self.name == "config" else None
        if config_groups is not None:
            groups = {heading: [] for heading in config_groups}
        for param in self.get_params(ctx):
            record = param.get_help_record(ctx)
            if record is None:
                continue
            names, explanation = record
            if param.name == "ws" and "destination" not in explanation.lower():
                explanation = "Workspace path; overrides shell and directory context for this command."
            key = names.split(",", 1)[0].split()[0]
            if config_groups is not None:
                section = next((heading for heading, names_in_group in config_groups.items()
                                if param.name in names_in_group), "OUTPUT AND SUPPORT")
            elif key in {"--fetch", "--init", "--name", "--version", "--core-file", "--core-module", "--setup", "--run", "--record", "--rtl", "--reg", "--doc", "--sw", "--export", "--py", "--report", "--view", "--unset-option", "--reset-options", "--wave"} or (key == "--top" and getattr(param, "is_flag", False)):
                section = "PRODUCTION  ·  creates or updates artifacts"
            elif key == "--validate":
                section = "VALIDATION  ·  accepts authored inputs or verifies recorded results"
            elif key in {"--summary", "--show", "--debug", "--list"}:
                section = "READING  ·  no implicit execution"
            elif key in {"--select", "--ws", "--project-root", "--spec-root", "--itf", "--level", "--lang", "--tool", "--backend", "--test", "--scope", "--run-id", "--top", "--viewer", "--display-backend", "--wave-format", "--wave-view", "--wave-layout", "--stage", "--analysis", "--revision", "--profile", "--activity", "--duty", "--path-limit", "--exploration"}:
                section = "SELECTION  ·  scope and filters"
            else:
                section = "OUTPUT AND SUPPORT"
            groups[section].append((click.style(names, fg=BLUE, bold=True), explanation))
        for heading, records in groups.items():
            if records:
                with formatter.section(click.style(heading, fg=ORANGE, bold=True)):
                    formatter.write_dl(records)


class FlowHelpCommand(StructuredHelpCommand):
    """Group existing Click options by purpose without altering their semantics."""

    def __init__(self, *args, include_all=True, **kwargs):
        """Expose preference controls, omitting result filters where inapplicable."""
        super().__init__(*args, **kwargs)
        self.params.extend([
            click.Option(["--isolated"], is_flag=True, help=(
                "Ignore saved CLI preferences and do not remember new overrides. "
                "For reproducible scripts and CI. Explicit Config preference updates still apply. "
                "--ws overrides FLEXSOC_WS for one invocation. "
                "Artifacts and Evidence are not isolated.")),
            click.Option(["--rich", "rich_output"], is_flag=True, help="Use and remember Rich presentation."),
            click.Option(["--log"], is_flag=True, expose_value=False, help="Read the latest recorded command transcript for this workspace and explicit scope; no tool execution."),
        ])
        if include_all:
            self.params.append(click.Option(["--all", "all_values"], is_flag=True,
                help="Ignore saved scope filters for a view or HTML report."))
        if not any(param.name == "plain" for param in self.params):
            self.params.append(click.Option(["--plain", "plain_output"], is_flag=True, help="Use and remember plain presentation."))

    def invoke(self, ctx: click.Context):
        """Apply preferences only after Click has parsed and validated option types."""
        from flexsoc.interfaces.cli.settings import invoke_with_settings
        return invoke_with_settings(self, ctx, super().invoke)
