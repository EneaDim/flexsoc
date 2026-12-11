"""Readable Click help shared by FlexSoC commands.

Only the help renderer is customized: parsing, command execution and exit
codes remain Click's responsibility. Output is colored on a terminal and
plain text when redirected or when NO_COLOR is set.
"""

from __future__ import annotations

import click


from flexsoc.interfaces.cli.output import ORANGE_RGB as ORANGE, BLUE_RGB as BLUE


class FlowHelpCommand(click.Command):
    """Group existing Click options by purpose without altering their semantics."""

    def __init__(self, *args, **kwargs):
        """Expose shared preference controls on every public Click command."""
        super().__init__(*args, **kwargs)
        self.params.extend([
            click.Option(["--isolated"], is_flag=True, help=(
                "Ignore saved CLI preferences and do not remember new overrides. "
                "For reproducible scripts and CI. Explicit Config preference updates still apply. "
                "--ws overrides FLEXSOC_WS for one invocation. "
                "Artifacts and Evidence are not isolated.")),
            click.Option(["--all", "all_values"], is_flag=True, help="Ignore saved scope filters for a view or HTML report."),
            click.Option(["--rich", "rich_output"], is_flag=True, help="Use and remember Rich presentation."),
        ])
        if not any(param.name == "plain" for param in self.params):
            self.params.append(click.Option(["--plain", "plain_output"], is_flag=True, help="Use and remember plain presentation."))

    def invoke(self, ctx: click.Context):
        """Apply preferences only after Click has parsed and validated option types."""
        from flexsoc.interfaces.cli.settings import invoke_with_settings
        return invoke_with_settings(self, ctx, super().invoke)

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
        for param in self.get_params(ctx):
            record = param.get_help_record(ctx)
            if record is None:
                continue
            names, explanation = record
            if param.name == "ws" and "destination" not in explanation.lower():
                explanation = "Workspace path; overrides FLEXSOC_WS for this command only."
            key = names.split(",", 1)[0].split()[0]
            if key in {"--fetch", "--init", "--name", "--version", "--core-file", "--core-module", "--setup", "--run", "--record", "--rtl", "--reg", "--doc", "--sw", "--export", "--py", "--report", "--unset-option", "--reset-options", "--wave"} or (key == "--top" and getattr(param, "is_flag", False)):
                section = "PRODUCTION  ·  creates or updates artifacts"
            elif key == "--validate":
                section = "VALIDATION  ·  accepts authored inputs or verifies recorded results"
            elif key in {"--summary", "--show", "--debug", "--list"}:
                section = "READING  ·  no implicit execution"
            elif key in {"--select", "--ws", "--project-root", "--spec-root", "--itf", "--level", "--lang", "--tool", "--backend", "--test", "--scope", "--run-id", "--top", "--viewer", "--display-backend", "--wave-format", "--wave-view", "--wave-layout", "--stage", "--analysis", "--revision"}:
                section = "SELECTION  ·  scope and filters"
            else:
                section = "OUTPUT AND SUPPORT"
            groups[section].append((click.style(names, fg=BLUE, bold=True), explanation))
        for heading, records in groups.items():
            if records:
                with formatter.section(click.style(heading, fg=ORANGE, bold=True)):
                    formatter.write_dl(records)
