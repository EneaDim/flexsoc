"""Public CSR-first formal command and result rendering."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from flexsoc.api.dv.rtl.formal.api import FormalAPI
from flexsoc.interfaces.cli.review import ReviewCommand
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.config.context import Workspace, repository_root
from flexsoc.tasks.dv.rtl.formal.formal import FormalRequest, MODES
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES


class FormalCLI:
    """Expose the independent FORMAL lifecycle using the existing CLI conventions."""

    @staticmethod
    @click.command(cls=ReviewCommand, review_stage="formal", help="""Verify the CSR integration contract and optional authored IP properties.

\b
CHECKS
  CSR register core: decode, read data, reset, field access/update semantics,
    supported hardware write/read strobes (registered or combinational).
  CSR transport: legal request/response, address, data and response deadline
    on RegIface, TL-UL and AXI-Lite (AXI-Lite includes independent AW/W).
  CSR top: bus, clock, reset and register/core connectivity; access cover.
  IP: named assertions, assumptions and covers from the authored source set.
    Optional; L2 consumes only CSR proof and cover Evidence.

\b
WORKFLOW
  1. SETUP     Create formal.json and source folders.
  2. VALIDATE  Accept authored inputs; does not prove them.
  3. RUN       Prove and cover selected obligations with SBY.
  4. INSPECT   Summary/show read recorded results without executing tools.

\b
QUICK START
  fx formal --setup
  fx formal --validate
  fx formal --run --scope csr --itf axi_lite --isolated
  fx formal --summary --scope csr --itf axi_lite --require-eligible --isolated
  fx formal --run --scope ip --itf reg_iface   # optional IP checks
  fx formal --run --scope ip --itf axi         # authored SoC targets

\b
FILES / RESULTS
  RUN/dv/rtl/formal/formal.json, vip/, tb/, harness/, assumptions/, cover/
  results/<interface>/<target>/<mode>/summary.json and native run artifacts.
  Prove: unbounded safety; BMC: bounded search, not proof; cover: witness.
  Default mode all = prove + cover. Summary shows elapsed job time and budget.

\b
LIMITATIONS / PREREQUISITES
  Accepted formal sources, clean Filelist and current CSR RTL; pinned tools.
  SBY/Slang/Yosys + Bitwuzla; ABC PDR for AXI-Lite transport prove.
  CSR: synchronous 32-bit registers, legal aligned full-word accesses,
  one outstanding transaction, ready master; no full bus compliance claim.
  Authored SVA is limited to the supported frontend subset. No liveness.
  L2 requires eligible CSR results, not BMC-only success or diagnostic tools.
""",
                   context_settings={"help_option_names": ["-h", "--help"]})
    @click.option("--ws", type=click.Path(path_type=Path), help="Workspace (default: selected).")
    @click.option("--project-root", type=click.Path(path_type=Path), default=repository_root)
    @click.option("--setup", is_flag=True, help="Create formal configuration and source folders.")
    @click.option("--validate", is_flag=True, help="Accept authored formal sources, without proving them.")
    @click.option("--run", "run_flag", is_flag=True, help="Execute selected formal obligations.")
    @click.option("--summary", is_flag=True, help="Read latest recorded attempts (default).")
    @click.option("--show", is_flag=True, help="Read detailed per-property outcomes and artifacts.")
    @click.option("--itf", type=click.Choice((*RTL_INTERFACES, "all")), default="all")
    @click.option("--scope", type=click.Choice(("csr", "ip", "all")), default="csr",
                  help="CSR integration (default/L2), optional authored IP/SoC properties, or both.")
    @click.option("--target", help="Select csr_core_<bank>, csr_<bank>, csr_top; with --scope ip, select ip or ip_<name>.")
    @click.option("--mode", type=click.Choice((*MODES, "all")), default="all", help="all = prove + cover.")
    @click.option("--depth", type=click.IntRange(min=1))
    @click.option("--timeout", type=click.IntRange(min=1), help="Seconds per proof job.")
    @click.option("--force", is_flag=True, help="Replace formal.json on setup only.")
    @click.option("--allow-unpinned", is_flag=True, help="Run non-pinned tools for diagnostics only (not eligible).")
    @click.option("--require-eligible/--no-require-eligible", default=False, help="Fail a read-only view unless every selected target is eligible.")
    @click.option("--plain", is_flag=True, help="Plain text rendering.")
    @click.option("--json", "as_json", is_flag=True)
    def command(ws, project_root, setup, validate, run_flag, summary, show, itf, scope, target,
                mode, depth, timeout, force, allow_unpinned, require_eligible, plain, as_json):
        """Validate options, invoke the API once and render only observed results."""
        if sum((setup, validate, run_flag, summary, show)) > 1:
            raise click.UsageError("select exactly one FORMAL action")
        if (force and not setup) or ((depth or timeout) and not run_flag):
            raise click.UsageError("--force is setup-only; --depth and --timeout are run-only")
        if allow_unpinned and not run_flag:
            raise click.UsageError("--allow-unpinned is run-only")
        if require_eligible and (setup or validate or run_flag or mode != "all"):
            raise click.UsageError("--require-eligible requires a read-only view with --mode all")
        if setup or validate:
            from click.core import ParameterSource
            ctx = click.get_current_context()
            if any(ctx.get_parameter_source(key) == ParameterSource.COMMANDLINE
                   for key in ("itf", "scope", "target", "mode")):
                raise click.UsageError("setup and validate operate on the whole formal source set")
            itf, scope, target, mode = "all", "all", None, "all"
        action = "setup" if setup else "validate" if validate else "run" if run_flag else "show" if show else "summary"
        try:
            workspace = Workspace(ws).root
            root = project_root.expanduser().resolve()
            result = FormalAPI().execute(
                FormalRequest(root, workspace, action, itf, scope, mode, target, depth, timeout, force, allow_unpinned))
        except (OSError, ValueError, RuntimeError, ImportError, KeyError) as exc:
            raise click.ClickException(str(exc)) from exc
        data = result.as_dict()
        if as_json:
            click.echo(json.dumps(data, indent=2, sort_keys=True))
        else:
            render(data, show, plain)
        if (run_flag and result.status != "COMPLETED") or (
                require_eligible and data["acceptance"] != "ELIGIBLE"):
            raise click.exceptions.Exit(1)

    @classmethod
    def run(cls, argv: list[str]) -> int:
        """Return the normal Click exit status to the shared dispatcher."""
        try:
            result = cls.command.main(args=argv, prog_name="fx formal", standalone_mode=False)
            return result if isinstance(result, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code


def render(data: dict, show: bool, plain: bool) -> None:
    """Present proof outcomes, pin policy, eligibility and native source locations separately."""
    color = False if plain else None
    click.echo(render_table("RTL FORMAL · " + data["action"].upper(), ("Field", "Value"), [
        ("Workspace", data["workspace"]), ("Operation", data["status"]),
        ("Authored evidence", data["accepted"]), ("Formal acceptance", data["acceptance"]),
        ("L2 qualification", data["qualification"])], color=color))
    records = data["records"]
    if not records and not data["targets"]:
        return
    click.echo(render_table("PROPERTY OUTCOMES (attempt counts)", ("Outcome", "Count"),
                            data["counts"].items(), color=color))
    if show and records:
        click.echo(render_table("PROOF JOBS", ("Interface", "Target", "Mode", "Engine", "Native", "Evidence",
              "Toolchain", "Policy", "Depth", "Timeout (s)", "Elapsed (s)"),
            [(r["interface"], r["target"], r["mode"], r.get("engine", "UNKNOWN"), r.get("native_status", "ERROR"), r["evidence"],
              r.get("toolchain_status", "UNKNOWN"), r.get("execution_policy", "UNKNOWN"),
              r.get("requested_depth", "—"), r.get("timeout_s", "—"),
              f"{r['elapsed_s']:.2f}" if r.get("elapsed_s") is not None else "—") for r in records], color=color))
        versions = sorted({(name, tool.get("version", "UNKNOWN"), r.get("pins", {}).get(name, "—"))
                           for r in records for name, tool in r.get("tools", {}).items()})
        if versions:
            click.echo(render_table("OBSERVED TOOLCHAIN", ("Tool", "Observed", "Pin"), versions, color=color))
    if show and data["targets"]:
        click.echo(render_table("FORMAL ACCEPTANCE", ("Interface", "Target", "Proof", "Eligibility", "Open issues"),
            [(t["interface"], t["target"], t["proof_status"], t["technical_eligibility"],
              ", ".join(t["issues"]) or "—") for t in data["targets"]], color=color))
    if not show and data["targets"]:
        # Eligibility is a separate engineering decision. Keep its blockers
        # visible without repeating the inventory of individual proof jobs.
        targets = data["targets"]
        issues = sorted({issue for target in targets for issue in target["issues"]})
        eligible = sum(target["technical_eligibility"] == "ELIGIBLE" for target in targets)
        click.echo(render_table("FORMAL ACCEPTANCE", ("Eligible targets", "Proof jobs", "Open issue types"),
                                [(f"{eligible}/{len(targets)}", len(records), ", ".join(issues) or "—")], color=color))
        click.echo("Details: fx formal --show")
    for r in records:
        label = f"{r['interface']}/{r['target']}/{r['mode']}"
        if r.get("diagnostic"):
            click.echo(f"{label}: {r.get('diagnostic_code', 'ERROR')} — {r['diagnostic']}")
            if r.get("native_error"):
                click.echo(r["native_error"])
            if r.get("directory"):
                click.echo(f"Artifacts: {r['directory']}")
        if not show:
            continue
        click.echo(render_table(label, ("Property", "Result", "Vacuity", "RTL source", "Trace"), [
            (p["id"], p["status"] + (" (bounded PASS)" if p.get("bounded_status") == "PASS" else ""),
             p.get("vacuity_status", "—"), p.get("source") or p.get("declared_source") or "—", p.get("trace") or "—")
            for p in r["properties"]], color=color))
        if r.get("assumptions"):
            click.echo(render_table("ASSUMPTIONS", ("Name", "RTL source"),
                [(a["hierarchy"], a.get("source") or a.get("declared_source") or "—") for a in r["assumptions"]], color=color))
        for p in r["properties"]:
            if p.get("diagnostic"):
                click.echo(f"{p['id']}: {p['diagnostic']}")
        click.echo(f"Artifacts: {r.get('directory', '—')}")
