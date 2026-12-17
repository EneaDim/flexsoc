"""Public CLI entrypoint: a single command catalogue and lazy dispatch."""

from __future__ import annotations

import sys
from importlib import import_module

import click

from flexsoc.interfaces.cli.output import ORANGE_RGB, BLUE_RGB

from flexsoc.executors.command_log import latest_log, log_directory, log_invocation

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
    'qualify': ('core.qualify.command', 'QualifyCLI', 'Attest scoped L1/L2/L3/L4 qualification against published evidence'),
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
    'dft': ('dv.rtl.dft.command', 'DftCLI', 'Screen pre-scan shift-mode RTL testability'),
    'tb': ('dv.rtl.functional.tb', 'TBCLI', 'Prepare and validate Cocotb testbench structure'),
    'rtest': ('dv.rtl.functional.command', 'RTLTestsCLI', 'Validate and execute functional RTL scenarios'),
    'coverage': ('dv.rtl.functional.coverage', 'CoverageCLI', 'Aggregate recorded instrumented Verilator coverage'),
    'formal': ('dv.rtl.formal.command', 'FormalCLI', 'Prove CSR access and authored IP properties'),
    'pdk': ('core.pdk.command', 'PDKCLI', 'Select and accept portable technology views'),
    'syn': ('syn.command', 'SynCLI', 'Map RTL to a technology netlist; optional electrical repair'),
    'sta': ('signoff.command', 'StaCLI', 'Analyze static timing for mapped or implemented netlists'),
    'power_estimate': ('signoff.command', 'PowerEstimateCLI', 'Power estimate for mapped or implemented netlists'),
    'ppa': ('review', 'PPACLI', 'Explore synthesis profiles with timing and power before implementation'),
    'gls': ('signoff.command', 'GlsCLI', 'Simulate one gate-level workload'),
    'power_analysis': ('signoff.command', 'PowerAnalysisCLI', 'Power analysis for mapped or implemented netlists'),
    'fusion': ('signoff.command', 'FusionCLI', 'Fusion for mapped or implemented netlists'),
    'eqy': ('signoff.command', 'EqyCLI', 'Prove mapped or implemented netlist equivalence'),
    'impl': ('impl.command', 'ImplCLI', 'Implement the mapped netlist with ORFS checkpoints'),
    'signoff': ('signoff.command', 'SignoffCLI', 'Inspect recorded signoff results'),
    'report': ('review', 'ReportCLI', 'Generate or view the offline IP engineering dashboard'),
    'soc': ('design.soc.command', 'SocCLI', 'Compose selected SoC releases and generate the interconnect'),
}


class FlexSoCCLI:
    """Route active engineering commands without initializing unrelated domains."""

    def help(self) -> None:
        """Introduce the contract-driven workflow without touching the workspace."""
        click.echo(click.style("FlexSoC — Contract-driven IP & SoC qualification", fg=ORANGE_RGB, bold=True))
        click.echo("Standardized ASIC development from specifications to verification,")
        click.echo("with traceability and reproducible evidence for qualified releases.")
        click.echo(click.style("\nUSAGE", fg=ORANGE_RGB, bold=True))
        click.echo("  fx <command> [OPTIONS]\n  fx <command> -h\n  fx -h  |  fx --help")
        click.echo(click.style("\nWORKFLOW", fg=ORANGE_RGB, bold=True))
        width = max(map(len, COMMANDS)) + 1
        for command, (_, _, purpose) in COMMANDS.items():
            click.echo(f"  {click.style(command.ljust(width), fg=BLUE_RGB)} {purpose}")
        click.echo(click.style("\nQUICK START", fg=ORANGE_RGB, bold=True))
        click.echo("  fx doctor --show")
        click.echo("  fx config --init --name demo --ws workspace/runs/demo")
        click.echo("  cd workspace/runs/demo")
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
        click.echo("  fx trace --run --level L1")
        click.echo("  fx qualify --level L1 --run")
        click.echo("  fx package --save --level L1")
        click.echo("\nCLI CONTEXT: enter a workspace; --ws takes precedence over directory discovery, then FLEXSOC_WS. Compatible preferences are remembered per workspace; actions and qualification levels are not. Use --isolated to ignore saved options and avoid remembering overrides in automation.")
        click.echo("  fx config --show --options  |  fx config --unset-option NAME  |  fx config --reset-options")

    def __call__(self, argv: list[str] | None = None) -> int:
        """Dispatch the command and return its shell exit status."""
        args = list(sys.argv[1:] if argv is None else argv)
        if not args or args == ["-h"] or args == ["--help"]:
            self.help()
            return 0
        # Log inspection is read-only and never dispatches an engineering Task.
        if "--log" in args and not {"--help", "-h"}.intersection(args):
            if args[0] not in COMMANDS:
                return self.dispatch(args)
            # Inspection accepts only scope options, never a production action.
            selectors = {"--ws", "--itf", "--stage", "--test", "--analysis"}
            flags = {"--log", "--show", "--isolated", "--plain", "--rich"}
            remaining = iter(args[1:])
            for option in remaining:
                if option in selectors:
                    value = next(remaining, "")
                    if not value or value.startswith("--"):
                        print(f"Missing value for {option}", file=sys.stderr)
                        return 2
                elif option in flags or ("=" in option and option.split("=", 1)[0] in selectors and option.split("=", 1)[1]):
                    continue
                else:
                    print(f"--log accepts only read-only scope options, not {option}", file=sys.stderr)
                    return 2
            try:
                path = latest_log(args)
                with path.open(encoding="utf-8", errors="replace") as stream:
                    for line in stream:
                        click.echo(line, nl=False)
            except (OSError, ValueError) as exc:
                print(str(exc), file=sys.stderr)
                return 1
            return 0
        # Independent offline snapshots may save CLI preferences, never source technical results.
        if args[0] in {"report", "ppa"}:
            return self.dispatch(args)
        if "--view" in args or "--report" in args:
            from flexsoc.interfaces.cli.review import REVIEW_STAGES
            if args[0] in REVIEW_STAGES:
                return self.dispatch(args)
        # Native producer actions share command transcripts, not just DV.
        # Read-only views/help do not create operational files.
        logged_actions = {"--run", "--fetch", "--top", "--rtl", "--reg", "--doc", "--sw", "--export", "--py", "--wave", "--report", "--clean"}
        if args[0] in {"mtest", "rtest"}:
            logged_actions.add("--view")
        if args[0] in {"tb", "rtest", "lint", "coverage", "cdc", "rdc", "dft", "formal"}:
            logged_actions.update({"--setup", "--validate"})
        elif args[0] in {"rtl", "csr", "graph", "flist", "sdc", "soc"}:
            logged_actions.add("--validate")
        if {"--help", "-h"}.intersection(args) or args[0] not in COMMANDS or not logged_actions.intersection(args[1:]):
            return self.dispatch(args)
        try:
            directory = log_directory(args)
            if not (directory.parent / "settings.json").is_file():
                return self.dispatch(args)
        except (FileNotFoundError, ValueError):
            # Let Click diagnose invalid options before selecting a workspace.
            return self.dispatch(args)
        with log_invocation(args) as path:
            try:
                status = self.dispatch(args)
            except BaseException:
                if "--json" not in args:
                    print(f"  Command log: {path.resolve()}", file=sys.stderr)
                raise
            with path.open("a", encoding="utf-8") as record:
                record.write(f"Exit code: {status}\n")
            if status != 0 and "--json" not in args:
                print(f"  Command log: {path.resolve()}", file=sys.stderr)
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
