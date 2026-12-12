"""CLI presentation for offline engineering reviews and explicit PPA exploration."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil
import subprocess
import sys
import webbrowser

import click
from click.core import ParameterSource

from flexsoc.interfaces.cli.help import FlowHelpCommand, StructuredHelpCommand, workflow_help
from flexsoc.tasks.config.context import Workspace, repository_root
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES, IP_INTERFACES


REVIEW_STAGES = {"graph", "sdc", "lint", "cdc", "rdc", "formal", "syn", "sta",
                 "power_estimate", "power_analysis", "fusion"}


def open_report(path: Path | None) -> None:
    """Request a browser without executing a technical producer or hiding its status."""
    from flexsoc.executors.process import ExecutionContext

    if path is None or not path.is_file() or path.is_symlink():
        raise click.ClickException(f"Report not available: {path}")
    runner = ExecutionContext.current().processes
    try:
        if executable := shutil.which("wslview"):
            runner.launch([executable, str(path)], start_new_session=True)
            click.echo("Browser launch requested.")
        elif (explorer := shutil.which("explorer.exe")) and (wslpath := shutil.which("wslpath")):
            result = runner.run([wslpath, "-w", str(path)], capture_output=True, text=True, check=True)
            runner.launch([explorer, result.stdout.strip()], start_new_session=True)
            click.echo("Browser launch requested.")
        elif not webbrowser.open(path.absolute().as_uri()):
            click.echo(f"No browser available. Open: {path}", err=True)
    except (OSError, RuntimeError, webbrowser.Error) as exc:
        click.echo(f"Browser launch failed: {exc}. Open: {path}", err=True)
    except subprocess.CalledProcessError as exc:
        click.echo(f"Browser path conversion failed: {exc}. Open: {path}", err=True)


def output_root(workspace: Path, project: Path, stage: str) -> Path:
    """Locate the independent snapshot collection for one workspace and stage."""
    root = workspace.with_name(workspace.name + "-reports")
    if root.is_relative_to(project):
        root = project.with_name(project.name + "-reports") / workspace.name
    return root / stage


def default_output(workspace: Path, project: Path, stage: str) -> Path:
    """Choose a fresh timestamped snapshot without overwriting prior trials."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return output_root(workspace, project, stage) / stamp


def generate(stage: str, ws: Path | None, project_root: Path, interface: str,
             abstraction: str, tests: tuple[str, ...], output: Path | None,
             exploration: Path | None = None, view: bool = False) -> int:
    """Render exactly the selected report using the existing offline readers."""
    from flexsoc.reporting.service import generate_review

    try:
        workspace, project = Workspace(ws).root, Workspace(project_root).root
        if interface not in RTL_INTERFACES:
            raise ValueError("select one concrete --itf for the report")
        destination = output or default_output(workspace, project, stage)
        status = generate_review(stage, workspace, project, interface, abstraction,
                                 tests, destination, exploration)
        path = destination.resolve() / "index.html"
        click.echo(f"Report: {path}")
        if view:
            open_report(path)
        return status
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        raise click.ClickException(str(exc)) from exc


class ReviewCommand(FlowHelpCommand):
    """Add explicit report actions to supported commands, not to unrelated Tasks."""

    def __init__(self, *args, review_stage: str, native_report: bool = False, **kwargs):
        """Declare common options while preserving the original native explorers."""
        super().__init__(*args, **kwargs)
        self.review_stage = review_stage
        self.native_report = native_report
        self.params.append(click.Option(["--view"], is_flag=True,
                                        help="Generate the HTML report and request browser opening."))
        if not native_report:
            self.params.extend([
                click.Option(["--report"], is_flag=True, help="Generate an offline HTML snapshot; no native tools."),
                click.Option(["--report-output"], type=click.Path(path_type=Path),
                             help="New independent output directory for --report/--view.")])

    def invoke(self, ctx: click.Context):
        """Keep report actions mutually exclusive with engineering production."""
        p = ctx.params
        view = p.pop("view")
        if self.native_report:
            if view:
                p["report"] = p["open_report"] = True
            return super().invoke(ctx)
        requested = p.pop("report")
        output = p.pop("report_output")
        if not (requested or view):
            if output is not None:
                raise click.UsageError("--report-output requires --report or --view")
            return super().invoke(ctx)
        # Whole-stage HTML snapshots intentionally do not silently apply saved
        # tool, priority, owner, mode, target or workload filters.
        allowed = {"ws", "project_root", "itf", "isolated", "all_values", "stage", "test",
                   "report", "view", "report_output"}
        for name in p:
            if name not in allowed and ctx.get_parameter_source(name) == ParameterSource.COMMANDLINE:
                raise click.UsageError(f"--report/--view cannot be combined with --{name.replace('_', '-')}")
        from flexsoc.interfaces.cli.settings import invoke_with_settings

        def render(context):
            values = context.params
            return generate(self.review_stage, values.get("ws"), values.get("project_root", repository_root()),
                            values.get("itf") or "reg_iface", values.get("stage", "post_syn"),
                            (values.get("test") or "smoke",), output, view=view)

        return invoke_with_settings(self, ctx, render, snapshot=True,
                                    only={"itf", "project_root", "stage", "test"})


class SnapshotCommand(StructuredHelpCommand):
    """Use the same workspace resolver without producer telemetry."""

    def invoke(self, ctx):
        """Resolve preferences before dispatching an independent snapshot action."""
        from flexsoc.interfaces.cli.settings import invoke_with_settings
        return invoke_with_settings(self, ctx, super().invoke, snapshot=True)


class StandaloneCLI:
    """Adapt a standalone Click workflow to the root CLI exit-code contract."""

    def run(self, argv: list[str]) -> int:
        """Invoke a single Click command and preserve its status."""
        try:
            result = self.command.main(args=argv, prog_name=f"fx {self.command.name}", standalone_mode=False)
            return int(result or 0)
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


@click.command("report", cls=SnapshotCommand, context_settings={"help_option_names": ["-h", "--help"]},
               help=workflow_help(
                   "Generate an IP engineering dashboard from existing results.",
                   "Select one RTL interface and abstraction; optionally include workload and PPA snapshots.\n"
                   "Generate HTML/JSON; --view also requests browser opening.",
                   "fx report --view --itf tlul\nfx report --view --itf tlul --exploration /path/to/ppa",
                   "New independent output: index.html, report.json and linked stage reports.",
                   "No native tools, automatic acceptance or qualification; missing results remain visible."))
@click.option("--report", is_flag=True, help="Generate the dashboard (default).")
@click.option("--view", is_flag=True, help="Generate and request browser opening.")
@click.option("--isolated", is_flag=True, help="Ignore saved preferences and do not remember overrides.")
@click.option("--ws", type=click.Path(path_type=Path))
@click.option("--project-root", type=click.Path(path_type=Path), default=repository_root)
@click.option("--itf", type=click.Choice(RTL_INTERFACES), default="reg_iface", show_default=True)
@click.option("--stage", type=click.Choice(("post_syn", "post_impl")), default="post_syn", show_default=True)
@click.option("--test", "tests", multiple=True, help="Workload name; repeat for additional workloads (default: smoke).")
@click.option("--exploration", type=click.Path(path_type=Path), help="Existing PPA exploration directory or JSON.")
@click.option("--output", type=click.Path(path_type=Path), help="New independent output directory.")
def dashboard_command(report, view, ws, project_root, itf, stage, tests, exploration, output):
    """Render the selected dashboard; return reader failure status if applicable."""
    return generate("dashboard", ws, project_root, itf, stage, tests or ("smoke",), output, exploration, view)


class ReportCLI(StandaloneCLI):
    """Expose the IP review command."""

    command = staticmethod(dashboard_command)


def ppa_interface(source: Path) -> str:
    """Infer only an unambiguous configured ASIC interface, never a guessed transport."""
    from flexsoc.tasks.core.evidence.store import EvidenceStore

    store = EvidenceStore(source)
    interfaces = [name for name in IP_INTERFACES
                  if store.checked_file(f"syn/{name}/settings.json").is_file()]
    if len(interfaces) != 1:
        choices = ", ".join(interfaces) or "none"
        raise click.UsageError(f"Cannot infer --itf (SYN settings: {choices}); select --itf explicitly. "
                               "Prepare and validate SYN settings before running PPA.")
    return interfaces[0]


def latest_ppa_output(source: Path, project: Path) -> Path:
    """Locate the most recent automatic PPA snapshot without modifying its files."""
    root = Workspace(output_root(source, project, "ppa")).root
    if root.is_dir():
        for path in sorted(root.iterdir(), reverse=True):
            if (not path.is_symlink() and path.is_dir()
                    and (path / "report.json").is_file() and not (path / "report.json").is_symlink()
                    and (path / "index.html").is_file() and not (path / "index.html").is_symlink()):
                report = json.loads((path / "report.json").read_text(encoding="utf-8"))
                if isinstance(report, dict) and report.get("schema") == 1 and report.get("source") == str(source):
                    return path
    raise ValueError(f"No automatic PPA snapshot in {root}; run fx ppa --run or use --view --output PATH.")


def ppa_command():
    """Declare the exploration CLI lazily, sharing the authoritative profile catalogue."""
    from flexsoc.tasks.syn.algorithms import SYNTHESIS_PROFILES

    @click.command("ppa", cls=SnapshotCommand, context_settings={"help_option_names": ["-h", "--help"]},
                   help=workflow_help(
                       "Explore ABC profiles through independent SYN, STA and vectorless power trials.",
                       "1. PREPARE  Accept Config, RTL filelist, SDC, PDK and SYN settings.\n"
                       "2. RUN      Compare profiles in independent workspaces with live native progress.\n"
                       "3. REVIEW   View timing, area, power and Pareto candidates; select explicitly.",
                       "fx ppa --run --view\n"
                       "fx ppa --run --profile area3 --profile delay0 --view\n"
                       "fx ppa --view\nfx ppa --refresh --view --output /path/to/exploration\n"
                       "fx ppa --select area8 --output /path/to/exploration",
                       "Default: sibling <workspace>-reports/ppa/<UTC timestamp>/ (or outside the repository).\n"
                       "index.html, report.json, inputs/ and trials/<profile>/; source technical inputs unchanged.",
                       "Requires an initialized source workspace, current accepted inputs and native tools.\n"
                       "No prior SYN run needed. No IMPL, GLS, EQY or automatic promotion.\n"
                       "--select verifies a current candidate and prints its workspace; no copy or tool run.\n"
                       "Interface, profiles and assumptions are remembered per workspace.\n"
                       "Unset ppa.profiles to restore the complete catalogue.\n"
                       "--require-complete also requires every requested trial to have valid measurements."))
    @click.option("--run", "execute", is_flag=True, help="Run the selected exploration and create HTML/JSON.")
    @click.option("--view", is_flag=True, help="Open the report; alone, open a previously generated exploration.")
    @click.option("--refresh", is_flag=True, help="Refresh HTML from saved JSON without executing trials.")
    @click.option("--select", "selected", type=click.Choice(SYNTHESIS_PROFILES),
                  help="Verify a feasible candidate and print its existing workspace path only.")
    @click.option("--isolated", is_flag=True, help="Ignore saved preferences and do not remember overrides.")
    @click.option("--ws", type=click.Path(path_type=Path), help="Accepted source workspace; defaults to FLEXSOC_WS.")
    @click.option("--project-root", type=click.Path(path_type=Path), default=repository_root,
                  help="FlexSoC repository root (default: enclosing checkout or current directory).")
    @click.option("--output", type=click.Path(path_type=Path),
                  help="New independent directory for --run; for reading, defaults to last saved exploration.")
    @click.option("--itf", type=click.Choice(IP_INTERFACES), help="Explicit or remembered interface; otherwise infer the sole interface with SYN settings.")
    @click.option("--profile", "profiles", multiple=True, type=click.Choice(SYNTHESIS_PROFILES),
                  help="Repeat to select profiles; remembered, or defaults to every supported profile.")
    @click.option("--activity", type=click.FloatRange(0, 1), default=0.1, show_default=True,
                  help="Common vectorless primary-input activity assumption.")
    @click.option("--duty", type=click.FloatRange(0, 1), default=0.5, show_default=True,
                  help="Common primary-input duty cycle.")
    @click.option("--path-limit", type=click.IntRange(1, 1000), default=10, show_default=True,
                  help="Maximum reported paths per timing mode/corner.")
    @click.option("--require-complete/--no-require-complete", default=False,
                  help="Fail if any requested trial lacks valid SYN, STA or power measurements; timing FAIL may be measured.")
    @click.pass_context
    def command(ctx, execute, view, refresh, selected, ws, project_root, output, itf, profiles, activity, duty, path_limit,
                require_complete):
        """Invoke the existing exploration once, retaining its feasible-candidate exit semantics."""
        try:
            if selected and (execute or view or refresh):
                raise click.UsageError("--select is independent of --run, --view and --refresh")
            if execute and refresh:
                raise click.UsageError("--refresh cannot be combined with --run")
            if not execute:
                if not (view or refresh or selected):
                    raise click.UsageError("select --run, --view, --refresh or --select")
                if any(ctx.get_parameter_source(name) == ParameterSource.COMMANDLINE for name in (
                        "itf", "profiles", "activity", "duty", "path_limit", "require_complete")):
                    raise click.UsageError("exploration settings require --run")
                if output is None:
                    from flexsoc.tasks.config.context import RuntimeSettings
                    source = Workspace(ws).root
                    saved = {} if ctx.meta.get("flexsoc_isolated") else RuntimeSettings(source).read()
                    previous = saved.get("ppa", {}).get("last_output")
                    output = Workspace(Path(previous)).root if previous else latest_ppa_output(source, Workspace(project_root).root)
                else:
                    if ctx.get_parameter_source("ws") == ParameterSource.COMMANDLINE or (not selected and ctx.get_parameter_source("project_root") == ParameterSource.COMMANDLINE):
                        raise click.UsageError("--view with --output does not require --ws or --project-root")
                    output = Workspace(output).root
                if selected:
                    from flexsoc.exploration.handoff import select_candidate
                    click.echo(str(select_candidate(output, selected, Workspace(project_root).root)))
                    return 0
                if refresh:
                    from flexsoc.exploration.report import render_snapshot
                    render_snapshot(output)
                click.echo(f"Report: {output / 'index.html'}")
                if view:
                    open_report(output / "index.html")
                return 0
            from flexsoc.exploration.synthesis import explore, exploration_status, require_source_configuration
            source = Workspace(ws).root
            require_source_configuration(source)
            project_root = Workspace(project_root).root
            itf = itf or ppa_interface(source)
            output = Workspace(output).root if output is not None else default_output(source, project_root, "ppa")
            click.echo(f"Workspace: {source}\nInterface: {itf}\nOutput: {output}")
            from flexsoc.interfaces.cli.output import progress_mode

            @contextmanager
            def stage_progress(profile: str, key: str):
                """Use the standard native observer for this candidate's actual stage."""
                stage = "power_estimate" if key == "vectorless" else key
                click.echo(f"\nPPA / {profile} / {stage}: running", err=True)
                context = f"{stage} / {itf} / PPA / {profile}"
                with progress_mode("rich", context, "run"):
                    yield

            result = explore(source, output, project_root, itf,
                             profiles or SYNTHESIS_PROFILES, activity, duty, path_limit,
                             stage_progress=stage_progress)
            click.echo(f"Report: {output / 'index.html'}")
            if view:
                open_report(output / "index.html")
            if not ctx.meta.get("flexsoc_isolated") and (output / "report.json").is_file():
                from flexsoc.tasks.config.context import RuntimeSettings
                RuntimeSettings(source).update(lambda data: data.setdefault("ppa", {}).update(last_output=str(output)))
            status = exploration_status(result, require_complete)
            if status:
                click.echo("PPA acceptance not met; inspect the retained trial diagnostics.", err=True)
            return status
        except (OSError, ValueError, RuntimeError) as exc:
            raise click.ClickException(str(exc)) from exc
    return command


class PPACLI(StandaloneCLI):
    """Expose the existing multi-profile exploration through fx."""

    def __init__(self):
        """Build the command using the current supported profile catalogue."""
        self.command = ppa_command()
