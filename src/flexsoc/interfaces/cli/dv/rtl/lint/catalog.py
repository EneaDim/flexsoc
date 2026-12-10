"""Read-only inspection of the repository-owned RTL warning policy."""
from __future__ import annotations

import json
import sys
from collections import Counter

import click

from flexsoc.interfaces.cli.help import FlowHelpCommand
from rich.console import Console
from rich.table import Table
from rich import box

from flexsoc.tasks.design.rtl.lint.catalog import inspect_rows
from flexsoc.tasks.design.rtl.lint.priority import TOOLS, PRIORITIES, read_policy, POLICY_PATH
from flexsoc.interfaces.cli.dv.rtl.lint.rendering import _use_color


class CatalogCLI:
    @staticmethod
    @click.command(cls=FlowHelpCommand, name="catalog", help='Inspect the lint policy catalog.', context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("--tool", type=click.Choice((*TOOLS, "all")), default="all", show_default=True)
    @click.option("--priority", type=click.Choice((*PRIORITIES, "all")), default="all", show_default=True)
    @click.option("--json", "as_json", is_flag=True, help="Machine-readable policy entries.")
    @click.option("--plain", is_flag=True, help="Disable ANSI colors.")
    def command(tool: str, priority: str, as_json: bool, plain: bool) -> None:
        try:
            rows = inspect_rows(tool, priority)
            policy = read_policy()
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise click.ClickException(str(exc)) from exc
        counts = Counter((row["tool"], row["priority"]) for row in rows)
        names = TOOLS if tool == "all" else (tool,)
        if as_json:
            click.echo(json.dumps({
                "schema": "flexsoc.lint.catalog.inspect.v1", "policy": str(POLICY_PATH),
                "tool": tool, "priority": priority, "default": policy["default"],
                "entries": rows, "counts": {
                    name: {level: counts[name, level] for level in PRIORITIES} for name in names
                },
                "notes": {"verible-syntax": "error/fatal P0; unmapped warnings default P2",
                          "unmapped": f"unlisted non-errors default {policy['default']}"}
            }, indent=2))
            return
        console = Console(force_terminal=_use_color(plain=plain), color_system="truecolor" if _use_color(plain=plain) else None)
        console.print("RTL LINT / CATALOG", style="bold #ff9b3d" if _use_color(plain=plain) else "")
        console.print(f"Policy: {POLICY_PATH}")
        console.print(f"Selected: tool={tool} priority={priority} | unlisted warnings={policy['default']}; error/fatal=P0")
        for name in names:
            subset = [row for row in rows if row["tool"] == name]
            summary = "  ".join(f"{level}={counts[name, level]}" for level in PRIORITIES)
            title = f"{name} / {summary}"
            table = Table(title=title, box=box.SIMPLE, show_edge=False, show_lines=False,
                          header_style="bold #64c9ff", title_style="bold #ff9b3d", expand=False)
            table.add_column("Priority", no_wrap=True)
            table.add_column("Warning code", no_wrap=True)
            for row in subset:
                level = row["priority"]
                style = {"P0": "bold red", "P1": "bold #ff9b3d", "P2": "bold yellow", "P3": "bold #64c9ff"}[level] if _use_color(plain=plain) else ""
                table.add_row(level, row["code"], style=style)
            console.print(table)
            if name == "verible-syntax":
                console.print("  No named lint rules: error/fatal=P0, warning=P2 by default.")
        console.print("Only explicit codes are listed. Unknown non-error codes use the policy default; original tool severity is preserved.")

    @classmethod
    def run(cls, argv: list[str]) -> int:
        try:
            cls.command.main(args=argv, prog_name="fx lint catalog", standalone_mode=False)
            return 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code
