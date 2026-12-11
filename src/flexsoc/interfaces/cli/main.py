"""Public CLI entrypoint: a single command catalogue and lazy dispatch."""

from __future__ import annotations

import sys
from importlib import import_module

import click

from flexsoc.interfaces.cli.output import ORANGE_RGB, BLUE_RGB

from flexsoc.executors.command_log import log_directory, log_invocation

# Static public commands: the same catalogue drives help and dispatch.
# Module imports remain lazy so help never initializes engineering stages.
COMMANDS = {
    'doctor': ('doctor.command', 'DoctorCLI', 'Inspect installed tools against the pinned toolchain'),
    'vendor': ('vendor.command', 'VendorCLI', 'Fetch explicitly selected, pinned vendor sources'),
    'config': ('config.command', 'ConfigCLI', 'Create and validate run configuration; inspect runtime context'),
    'spec': ('spec.command', 'SpecCLI', 'Create and accept IP specification documents'),
    'model': ('design.model.command', 'ModelCLI', 'Create and accept reference model sources'),
    'mtest': ('dv.model.command', 'ModelTestsCLI', 'Create, accept and run model test cases'),
    'trace': ('core.trace.command', 'TraceCLI', 'Connect requirements to observed Model and RTL Tests'),
    'qualify': ('core.qualify.command', 'QualifyCLI', 'Attest scoped L1/L2 qualification against published evidence'),
    'package': ('core.package.command', 'PackageCLI', 'Save, load or compact qualified releases'),
    'evidence': ('core.evidence.command', 'EvidenceCLI', 'Inspect recorded integrity and freshness'),
    'csr': ('design.rtl.csr.command', 'CSRCLI', 'Accept HJSON and generate RegGen collateral'),
    'fsm': ('design.rtl.fsm.command', 'FSMCLI', 'Accept FSM TXT/CSV and generate RTL, DOT and DV patterns'),
    'rtl': ('design.rtl.ip.command', 'RTLCLI', 'Accept the RTL core and generate per-interface tops'),
    'flist': ('design.rtl.flist.command', 'FilelistCLI', 'Resolve RTL source closure for one interface'),
    'graph': ('design.rtl.graph.command', 'GraphCLI', 'Elaborate a saved RTL filelist for one interface'),
    'sdc': ('design.rtl.sdc.command', 'SdcCLI', 'Accept and check per-interface SDC timing intent'),
    'lint': ('dv.rtl.lint.command', 'LintCLI', 'Run selected RTL analyzers and inspect diagnostics'),
    'cdc': ('dv.rtl.cdc.command', 'CdcCLI', 'Screen clock crossings from the saved graph'),
    'rdc': ('dv.rtl.rdc.command', 'RdcCLI', 'Screen reset crossings from the saved graph'),
    'tb': ('dv.rtl.functional.tb', 'TBCLI', 'Prepare and validate Cocotb testbench structure'),
    'rtest': ('dv.rtl.functional.command', 'RTLTestsCLI', 'Validate and execute functional RTL scenarios'),
    'coverage': ('dv.rtl.functional.coverage', 'CoverageCLI', 'Aggregate recorded instrumented Verilator coverage'),
    'formal': ('dv.rtl.formal.command', 'FormalCLI', 'Prove CSR access and authored IP properties'),
    'pdk': ('core.pdk.command', 'PDKCLI', 'Select and accept portable technology views'),
    'syn': ('syn.command', 'SynCLI', 'Map RTL and repair the technology netlist'),
    'impl': ('impl.command', 'ImplCLI', 'Implement the mapped netlist with ORFS checkpoints'),
    'signoff': ('signoff.command', 'SignoffCLI', 'Analyze mapped and implemented netlists'),
    'soc': ('design.soc.command', 'SocCLI', 'Compose selected SoC releases and generate the interconnect'),
}


class FlexSoCCLI:
    """Route active engineering commands without initializing unrelated domains."""

    def help(self) -> None:
        """Introduce the contract-driven workflow without touching the workspace."""
        click.echo(click.style("FlexSoC — Contract-driven IP & SoC qualification", fg=ORANGE_RGB, bold=True))
        click.echo("Standardized ASIC development from specifications to verification,")
        click.echo("with traceability and reproducible evidence for qualified releases.")
        click.echo("\nUSAGE\n  fx <command> [OPTIONS]\n  fx <command> -h\n  fx -h  |  fx --help")
        click.echo(click.style("\nWORKFLOW", fg=ORANGE_RGB, bold=True))
        for command, (_, _, purpose) in COMMANDS.items():
            click.echo(f"  {click.style(command.ljust(11), fg=BLUE_RGB)} {purpose}")
        click.echo(click.style("\nQUICK START", fg=ORANGE_RGB, bold=True))
        click.echo("  fx doctor --show")
        click.echo('  export FLEXSOC_WS="$PWD/workspace/runs/demo"')
        click.echo("  fx config --init --name demo")
        click.echo("  fx config --validate")
        click.echo("  fx spec --setup")
        click.echo("  fx model --setup --lang python")
        click.echo("  fx mtest --setup --lang python")
        click.echo("  # Author the specification, model and tests before validation.")
        click.echo("  fx spec --validate")
        click.echo("  fx model --validate")
        click.echo("  fx mtest --validate")
        click.echo("  fx mtest --run")
        click.echo("  fx mtest --show")
        click.echo("  fx evidence --summary")
        click.echo("  fx trace --run")
        click.echo("  fx qualify --level L1 --run")
        click.echo("  fx package --save")
        click.echo("\nCLI CONTEXT: export FLEXSOC_WS once in each shell; --ws overrides it for one command. Explicit options are remembered per workspace. Use --isolated to ignore saved options and avoid remembering overrides in automation.")
        click.echo("  fx config --show --options  |  fx config --reset-options")

    def __call__(self, argv: list[str] | None = None) -> int:
        """Dispatch the command and return its shell exit status."""
        args = list(sys.argv[1:] if argv is None else argv)
        if not args or args == ["-h"] or args == ["--help"]:
            self.help()
            return 0
        # Only the existing logged producer actions create command transcripts.
        # Other operations retain their read-only behavior and measurement policy.
        logged_actions = {
            "tb": {"--setup", "--validate"},
            "rtest": {"--setup", "--validate", "--run", "--clean", "--wave", "--report"},
            "coverage": {"--run", "--setup"}, "lint": {"--run", "--setup"},
            "cdc": {"--run", "--setup"}, "rdc": {"--run", "--setup"},
            "formal": {"--run", "--setup", "--validate"},
        }
        if {"--help", "-h"}.intersection(args) or not logged_actions.get(args[0], set()).intersection(args[1:]):
            return self.dispatch(args)
        try:
            log_directory(args)
        except (FileNotFoundError, ValueError):
            # Let Click diagnose invalid options before selecting a workspace.
            return self.dispatch(args)
        with log_invocation(args) as path:
            try:
                status = self.dispatch(args)
            except BaseException:
                print(f"Command log: {path}", file=sys.stderr)
                raise
            with path.open("a", encoding="utf-8") as record:
                record.write(f"Exit code: {status}\n")
            if status != 0:
                print(f"Command log: {path}", file=sys.stderr)
            return status

    def dispatch(self, args: list[str]) -> int:
        """Resolve one known command and invoke its Click adapter once."""
        entry = COMMANDS.get(args[0]) if args else None
        if entry is None:
            print(f"Unknown command: {args[0] if args else ''!r}. Use fx -h to see available commands.", file=sys.stderr)
            return 2
        module, name, _ = entry
        command = getattr(import_module(f"flexsoc.interfaces.cli.{module}"), name)
        return command().run(args[1:])


app = FlexSoCCLI()


if __name__ == "__main__":
    sys.exit(app())
