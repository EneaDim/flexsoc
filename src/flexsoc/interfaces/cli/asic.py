"""Common CLI action selection and Result rendering for the ASIC stages."""
import json
import sys
from pathlib import Path

import click

from flexsoc.interfaces.cli.help import FlowHelpCommand, workflow_help
from flexsoc.interfaces.cli.review import REVIEW_STAGES, ReviewCommand
from flexsoc.interfaces.cli.output import (render_table, rich_output, short_path, render_stage_status, format_bytes)
from flexsoc.tasks.config.config import Workspace
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES, ASIC_INTERFACES
from flexsoc.tasks.signoff.common import ANALYSES


DESCRIPTIONS = {
    "syn": "Map the accepted RTL and SDC to a technology netlist; electrical repair is optional.",
    "impl": "Place and route the recorded synthesis netlist using native ORFS checkpoints.",
    "signoff": "Read the independent mapped or implemented analysis results.",
    "sta": "Run setup and hold static timing analysis for each accepted Liberty corner; report worst paths and QoR (pre-CTS hold is advisory).",
    "power_estimate": "Estimate power from explicit input activity assumptions.",
    "gls": "Simulate one gate-level Scenario (smoke by default).",
    "power_analysis": "Measure gate-level workload power using a recorded GLS waveform.",
    "fusion": "Correlate recorded STA paths with recorded workload instance power; no EDA execution.",
    "eqy": "Prove netlist equivalence within explicit resource limits.",
}


def timing_number(value: float | None) -> str:
    """Format native timing values without inventing missing numbers."""
    return "—" if value is None else f"{value:.3f}"


def render_sta(details: dict, *, show: bool, root: Path | None = None) -> None:
    """Present per-corner timing QoR and bounded paths from recorded results."""
    corners = details.get("corners", {})
    if not corners:
        return
    rows = []
    for name, corner in corners.items():
        if "modes" not in corner:
            rows.append((name, "—", "FAIL", "—", "—", "—", "—", "—"))
            continue
        for mode, data in sorted(corner["modes"].items(), key=lambda pair: pair[0] != "setup"):
            rows.append((name, mode, f"{data['status']} ({data['role']})", timing_number(data["worst_slack_ns"]),
                         timing_number(data["wns"]), timing_number(data["tns"]), str(data["violating_endpoints"]),
                         str(data["reported_paths"])))
    click.echo(render_table("Timing QoR (ns)", ("Corner", "Check", "Status", "WS", "WNS", "TNS",
                                                     "Violating endpoints", "Reported paths"), rows))
    click.echo(render_table("Constraint and electrical QoR", ("Corner", "Clocks", "Endpoints", "Core constraints", "Review",
                                                               "Max slew", "Max cap", "Max fanout"),
        ((name, str(corner["clock_count"]), str(corner["timing_endpoints"]),
          "PASS" if corner["constraint_ok"] else "FAIL", corner.get("constraint_review_status", "PASS" if corner["constraint_review_ok"] else "REVIEW"),
          str(corner["max_slew_violations"]),
          str(corner["max_capacitance_violations"]), str(corner["max_fanout_violations"]))
         for name, corner in corners.items() if "modes" in corner)))
    for name, corner in corners.items():
        if corner.get("exempt_input_delay_ports"):
            click.echo(f"  {name}: advisory missing input delay: {', '.join(corner['exempt_input_delay_ports'])}")
    if show:
        for name, corner in corners.items():
            if "modes" not in corner:
                click.echo(f"{name}: {corner.get('reason', 'incomplete')}")
                continue
            for mode, data in sorted(corner["modes"].items(), key=lambda pair: pair[0] != "setup"):
                paths = sorted(data["paths"], key=lambda path: path["slack_ns"])
                click.echo(render_table(f"{name} / {mode} worst paths (ns)",
                    ("Startpoint", "Endpoint", "Group", "Clocks", "Arrival", "Required", "Slack", "Cells*"),
                    ((path["startpoint"], path["endpoint"], path["group"],
                      f"{path.get('source_clock') or '—'} → {path.get('target_clock') or '—'}",
                      timing_number(path.get("arrival_ns")), timing_number(path.get("required_ns")),
                      timing_number(path["slack_ns"]), path.get("intermediate_instances"))
                     for path in paths)))
                aliases = {}
                for path in paths:
                    start = path.get("start_aliases") or ([path["start_net"]] if path.get("start_net") else [])
                    end = path.get("end_aliases") or ([path["end_net"]] if path.get("end_net") else [])
                    if start or end:
                        aliases.setdefault((path["startpoint"], ", ".join(start) or "—"), []).append(
                            f"{path['endpoint']} ({', '.join(end) or '—'})")
                for (startpoint, alias), destinations in aliases.items():
                    click.echo(f"  Launch net · {startpoint}: {alias} · {len(destinations)} path(s)")
                    if len(destinations) == 1:
                        click.echo(f"    Capture: {destinations[0]}")
                click.echo("* Distinct intermediate data-path instances; excludes launch/capture instances.")
                click.echo(f"Report: {short_path(data['report'], root)}\nPaths JSON: {short_path(data['paths_json'], root)}")
            for key in ("script", "log", "checks_report", "clocks_report", "electrical_report", "parasitics_report", "sdf"):
                if key in corner:
                    path = corner[key]
                    if key == "log":
                        path = (root / path if root is not None else Path(path)).resolve()
                    else:
                        path = short_path(path, root)
                    click.echo(f"{key}: {path}")
    click.echo(f"QoR: {short_path(details['qor'], root) if root else details['qor']}\n"
               f"Summary: {short_path(details['summary'], root) if root else details['summary']}")


def render_qor(name: str, details: dict, *, show: bool, root: Path | None = None) -> None:
    """Render engineering quantities, with explicit missing-data and unit semantics."""
    metrics = details.get("qor_metrics", details)
    if not metrics:
        return
    if name == "syn":
        keys = ("cell_count", "cell_area", "known_cell_area", "area_unit", "coverage", "profile", "strategy", "corner")
    elif name == "impl":
        keys = tuple(metrics.get("metrics", {}))
        metrics = {**metrics, **metrics.get("metrics", {})}
        keys += ("coverage",)
    elif name in ("power_estimate", "power_analysis"):
        keys = ("corner", "activity_source", "activity", "duty", "internal_w", "switching_w", "dynamic_w",
                "leakage_w", "total_w", "annotated_pins", "unannotated_pins", "annotated_percent",
                "trace_window_energy_j_estimate", "instance_count", "negative_internal_instances",
                "negative_total_instances", "instance_power_model_review", "workload")
    elif name == "gls":
        keys = ("timing", "test", "seed", "inputs_applied", "checks", "failed_checks", "junit_cases", "build_jobs",
                "build_profile", "opt_fast", "opt_slow", "scope")
        metrics = {**metrics, "trace_duration_s": metrics.get("trace_window", {}).get("duration_s")}
        keys += ("trace_duration_s",)
    elif name == "eqy":
        keys = ("scope", "partitions", "proven_partitions", "failed_partitions", "unproven_partitions",
                "proof_percent", "runtime_s", "proof_timeout_s", "partition_timeout_s", "proof_depth", "proof_jobs", "multiclock")
    else:
        keys = ("corner", "workload", "total_w", "annotated_percent", "matched_stage_instances", "unique_path_instances",
                "unique_matched_instances", "match_percent", "unique_matched_power_w",
                "negative_total_instances", "instance_power_model_review", "semantics")
    rows = [(key, "N/A" if metrics[key] is None else f"{metrics[key]:.6g}" if isinstance(metrics[key], float) else metrics[key])
            for key in keys if key in metrics]
    if root is not None:
        labels = {"internal_w": "Internal power (W)", "switching_w": "Switching power (W)",
                  "dynamic_w": "Dynamic power (W)", "leakage_w": "Leakage power (W)",
                  "total_w": "Total power (W)", "cell_area_um2": "Cell area (µm²)",
                  "trace_window_energy_j_estimate": "Estimated trace energy (J)",
                  "trace_duration_s": "Trace duration (s)", "runtime_s": "Runtime (s)",
                  "setup_ws_ns": "Setup worst slack (ns)", "hold_ws_ns": "Hold worst slack (ns)"}
        rows = [(labels.get(key, key.replace("_", " ").capitalize()), value) for key, value in rows]
    if rows and (name != "impl" or any(metrics.get(k) is not None for k in keys if k != "coverage")):
        click.echo(render_table("Quality of Results", ("Metric", "Value"), rows))
    if name == "impl":
        history = metrics.get("intermediate", [])
        if history:
            selected = history if show else history[-1:]
            click.echo(render_table("Verified physical checkpoint QoR", ("Checkpoint", "Area (µm²)", "Util. (%)", "Setup WS (ns)", "Hold WS (ns)"),
                ((row["checkpoint"], timing_number(row["metrics"].get("cell_area_um2")),
                  timing_number(100 * row["metrics"]["utilization"] if row["metrics"].get("utilization") is not None else None),
                  timing_number(row["metrics"].get("setup_ws_ns")), timing_number(row["metrics"].get("hold_ws_ns"))) for row in selected)))
        if metrics.get("coverage") != "COMPLETE":
            click.echo(f"Final QoR coverage: {metrics.get('coverage', 'UNAVAILABLE')}")
        routing = metrics.get("routing", {})
        if routing.get("total"):
            total = routing["total"]
            click.echo(f"Global routing: {total['usage_percent']:.2f}% usage · overflow {total['overflow']}")
            if show:
                click.echo(render_table("Routing resources", ("Layer", "Usage (%)", "Overflow"),
                    ((layer["layer"], layer["usage_percent"], layer["overflow"]) for layer in routing["layers"])))
        for diagnostic in routing.get("diagnostics", []):
            click.echo(f"  {diagnostic['severity']} {diagnostic['code']}: {diagnostic['message']}")
    if name == "impl" and details.get("phases"):
        phases = details["phases"]
        completed = sum(phase["status"] in {"COMPLETED", "REUSED"} for phase in phases)
        reused = sum(phase["status"] == "REUSED" for phase in phases)
        click.echo(f"Physical checkpoints: {completed}/{len(phases)} verified · {reused} unchanged on resume")
        if show:
            attempt = Path(details["attempt"])
            click.echo(render_table("Physical implementation", ("Phase", "Status", "Elapsed", "Driver log"),
                ((phase["label"], phase["status"],
                  f"{phase['elapsed_seconds']:.2f} s" if phase.get("elapsed_seconds") is not None else "—",
                  str(attempt / phase["driver_log"]) if phase["status"] != "PENDING" else "—") for phase in phases)))
        else:
            for phase in phases:
                if phase["status"] == "FAILED":
                    click.echo(f"Failed phase: {phase['label']} — {phase.get('reason', 'native failure')}")
    if show and name == "syn":
        for label, key in (("Cell composition", "cell_categories"), ("Cell distribution", "cell_types"),
                           ("Missing Liberty area", "missing_area_cells")):
            if metrics.get(key):
                click.echo(render_table(label, ("Cell", "Count"), metrics[key].items()))
    if show and name == "impl" and metrics.get("checkpoints"):
        click.echo(render_table("Native checkpoints", ("Checkpoint", "Metric count", "Conflicts", "Report"),
            ((key, str(len(value["metrics"])), str(len(value["conflicting_keys"])), short_path(value["report"], root))
             for key, value in metrics["checkpoints"].items())))
    if show and name == "eqy" and metrics.get("partition_counts"):
        click.echo(render_table("Proof outcomes", ("Status", "Partitions"), metrics["partition_counts"].items()))
    if show and name == "fusion" and metrics.get("hotspots"):
        click.echo(render_table("Highest reported instance power", ("Instance", "Total (W)"),
            ((row["instance"], f"{row['total_w']:.6g}") for row in metrics["hotspots"])))
        click.echo(render_table("Setup path correlation", ("Startpoint", "Endpoint", "Slack (ns)", "Matched", "Unmatched"),
            ((row["startpoint"], row["endpoint"], f"{row['slack_ns']:.6g}", str(len(row["matched_instances"])),
              str(len(row["unmatched_instances"]))) for row in metrics["paths"])))
    # Keep one reference section and avoid listing the same file twice.
    candidates = list(details.get("artifacts", {}).items())
    candidates.extend((key, details[key]) for key in (
        "qor", "report", "instance_report", "timing_report", "wave", "attempt")
        if isinstance(details.get(key), str))
    references = []
    seen = set()
    for kind, path in candidates:
        display_path = short_path(path, root) if root else path
        if display_path not in seen:
            references.append((kind, display_path))
            seen.add(display_path)
    if references:
        click.echo(render_table("Artifacts and reports", ("Kind", "Path"), references))


def render_impl_diagnostics(observed: dict) -> None:
    """Display unsealed log observations separately from recorded technical QoR."""
    if not observed:
        return
    click.echo("\nNative attempt diagnostics (raw logs; not verified Evidence)")
    click.echo(f"Attempt: {observed['attempt']}")
    if observed["driver_logs"]:
        click.echo(render_table("Native driver summaries", ("Target log", "Elapsed", "Peak memory (KB)"),
            ((Path(row["log"]).name, row["elapsed"] or "—", row["peak_memory_kb"]
              if row["peak_memory_kb"] is not None else "—") for row in observed["driver_logs"])))
        for row in observed["driver_logs"]:
            click.echo(f"Log: {row['log']}")
    for route in observed["global_route"]:
        if route.get("report"):
            click.echo(f"Global routing log: {route['report']}")
        if route.get("total"):
            click.echo(f"Observed global routing overflow: {route['total']['overflow']}")
        for finding in route.get("diagnostics", []):
            click.echo(f"{finding['severity']} {finding['code']}: {finding['message']}")
    for route in observed["detailed_route"]:
        click.echo(f"Detailed routing log: {route['log']}")
        if route["iterations"]:
            click.echo(render_table("Observed detailed-routing violations", ("Iteration", "Violations"),
                ((row["iteration"] if row["iteration"] is not None else "—", row["violations"])
                 for row in route["iterations"])))
        if route["last_started_iteration"] is not None:
            click.echo(f"Last started iteration: {route['last_started_iteration']}")
        if route["last_resource_sample"]:
            sample = route["last_resource_sample"]
            click.echo(f"Last resource sample: {sample['elapsed']} · {sample['memory_mb']} MB")
        click.echo("Router completion message: " + ("observed" if route["complete_message_seen"] else "not observed"))
    for error in observed["errors"]:
        click.echo(f"Log read error: {error}")


def render_gls_diagnostics(rows: list[dict]) -> None:
    """Present measured build history separately from current functional Evidence."""
    click.echo(render_table("GLS attempt history (operational; not verified Evidence)",
        ("Attempt", "Profile", "Jobs", "Status", "Models (s)", "Compile (s)", "Sim (s)", "Build written", "Measurement"),
        ((Path(row["attempt"]).name, row["profile"] or "—", row["jobs"] or "—", row["status"] or "—",
          timing_number(row["models_s"]), timing_number(row["compile_s"]), timing_number(row["simulation_s"]),
          format_bytes(row["build_written_bytes"]) if row["build_written_bytes"] is not None else "—", row["measurement"])
         for row in rows)))
    click.echo(render_table("Native Verilation breakdown (seconds; raw log observations)",
        ("Attempt", "Elab", "Convert", "Internal build", "Verilator wall", "Remaining Make", "C++ files", "Status"),
        ((Path(row["attempt"]).name, timing_number(row["verilation"].get("elaboration_s")),
          timing_number(row["verilation"].get("conversion_s")), timing_number(row["verilation"].get("internal_build_s")),
          timing_number(row["verilation"].get("wall_s")), timing_number(row["remaining_make_s"]),
          row["verilation"].get("cpp_files") if row["verilation"].get("cpp_files") is not None else "—",
          row["verilation"]["status"]) for row in rows)))
    click.echo("Remaining Make includes C++ compilation, linking and orchestration; not separately timed.")
    for row in rows:
        click.echo(f"Attempt: {row['attempt']}")
        if row["metrics"]:
            click.echo(f"Metrics: {row['metrics']}")
        for log in row["logs"].values():
            click.echo(f"Log: {log}")
    click.echo("Compare profiles only with unchanged netlist, workload, seed, jobs and toolchain.")


def render_activity_diagnostics(data: dict) -> None:
    """Keep raw trace declaration counts distinct from native pin annotation."""
    click.echo("\nVCD declaration diagnostics (raw; not pin annotation or Evidence)")
    if data["status"] != "OBSERVED":
        click.echo(data["reason"])
        return
    click.echo(f"Trace: {data['wave']}")
    fields = ("scope", "root_declarations", "descendant_declarations", "descendant_scopes",
              "unique_value_codes", "underscore_declarations", "reported_leaf_instances",
              "underscore_leaf_instances", "leaf_instances_with_declarations", "leaf_declarations")
    click.echo(render_table("Trace structure", ("Metric", "Value"),
        ((key.replace("_", " ").capitalize(), data[key]) for key in fields)))
    if data["unmatched_examples"]:
        click.echo("Leaf names without exact VCD scope declarations (examples): " + ", ".join(data["unmatched_examples"]))
    click.echo("Scope-name matches do not establish native pin annotation or activity coverage.")


def asic_help(name: str) -> str:
    """Describe the actual stage lifecycle, selectors and independent prerequisites."""
    scope = "--itf tlul" + (" --stage post_syn" if name not in ("syn", "impl") else "")
    if name in ("gls", "power_analysis", "fusion", "signoff"):
        scope += " --test smoke"
    if name == "signoff":
        return workflow_help(DESCRIPTIONS[name], "Inspect recorded independent analyses; compare abstractions.",
                             f"fx signoff --show {scope}", "Existing signoff results; no new native artifacts.",
                             "Read-only aggregate. No implicit analysis or qualification.")
    prerequisites = {
        "syn": "Current filelist, accepted SDC and PDK; Yosys/ABC (OpenROAD for electrical strategy).",
        "impl": "Current mapped netlist, accepted technology and SDC; native ORFS/OpenROAD.",
        "sta": "Current netlist, accepted SDC and Liberty corners; native OpenSTA.",
        "power_estimate": "Current netlist, accepted technology and activity assumptions; native OpenSTA.",
        "gls": "Current netlist, cell models and accepted workload; native simulation tools.",
        "power_analysis": "Current matching GLS waveform, netlist and technology; native OpenSTA.",
        "fusion": "Current compatible STA and workload power results; no native tools.",
        "eqy": "Current netlist and corresponding RTL reference; native EQY and formal tools.",
    }
    files = f"RUN/{name}/<itf>/" if name in ("syn", "impl") else f"RUN/signoff/<stage>/<itf>/{name}/"
    if name in ("gls", "power_analysis", "fusion"):
        files += "<test>/"
    quick = "\n".join(f"fx {name} --{action} {scope}" for action in ("setup", "validate", "run", "show"))
    if name in REVIEW_STAGES:
        quick += f"\nfx {name} --view {scope}"
    if name == "impl":
        prerequisites[name] += " Show also reads raw native logs for the latest attempt, including interrupted attempts."
    if name == "gls":
        prerequisites[name] += " Show includes measured attempt history when CLI telemetry is available."
    if name == "power_analysis":
        prerequisites[name] += " Show also inspects VCD declarations referenced by the native power report."
    return workflow_help(DESCRIPTIONS[name], "SETUP → EDIT settings → VALIDATE → RUN → INSPECT.", quick,
                         files + "settings.json and attempts/ with stage-owned results.",
                         prerequisites[name] + " No implicit execution of other stages.")


def asic_command(name, api_type, request_type):
    """Declare shared actions for independent ASIC commands and a read-only aggregate."""
    @click.command(name=name, cls=ReviewCommand if name in REVIEW_STAGES else FlowHelpCommand,
                   **({"review_stage": name} if name in REVIEW_STAGES else {}), context_settings={"help_option_names": ["-h", "--help"]},
                   help=asic_help(name))
    @click.option("--ws", type=click.Path(path_type=Path), help="Workspace path.")
    @click.option("--itf", "itf", type=click.Choice(ASIC_INTERFACES if name in ("syn", "sta", "power_estimate", "gls", "power_analysis") else IP_INTERFACES), default="reg_iface", show_default=True,
                  help="One RTL interface.")
    @click.option("--setup", is_flag=True, help="Create missing editable settings; preserve existing edits.")
    @click.option("--validate", is_flag=True, help="Validate and accept authored settings.")
    @click.option("--run", "produce", is_flag=True, help="Execute native tools with accepted prerequisites.")
    @click.option("--summary", is_flag=True, help="Read recorded outcome and freshness (default).")
    @click.option("--show", is_flag=True, help="Read detailed recorded metrics and artifact paths.")
    @click.option("--json", "as_json", is_flag=True, help="Emit structured JSON.")
    @click.pass_context
    def command(ctx, ws, itf, setup, validate, produce, summary, show, as_json, stage="post_syn", test="smoke", new_attempt=False, reuse=False):
        """Construct the typed Request, invoke the API once and render its Result."""
        if sum((setup, validate, produce, summary, show)) > 1:
            raise click.UsageError("choose exactly one action")
        if (new_attempt or reuse) and (not produce or (new_attempt and reuse)):
            raise click.UsageError("--new-attempt and --reuse are mutually exclusive run-only options")
        if name == "signoff" and (setup or validate or produce):
            raise click.UsageError("signoff is read-only; run the independent analysis commands")
        action = "setup" if setup else "validate" if validate else "run" if produce else "show" if show else "summary"
        try:
            selectors = {} if name in ("syn", "impl") else {"stage": stage, "test": test}
            result = api_type().execute(request_type(action=action, run_dir=ws, interface=itf,
                                                     new_attempt=new_attempt, reuse=reuse, **selectors))
        except (OSError, ValueError, RuntimeError) as exc:
            raise click.ClickException(str(exc)) from exc
        observed = {}
        if name == "impl" and show:
            from flexsoc.tasks.impl.diagnostics import inspect_latest_attempt
            observed = inspect_latest_attempt(Path(result.settings).parent)
        gls_history = []
        if name == "gls" and show:
            from flexsoc.tasks.signoff.gls.diagnostics import inspect_attempts
            folder = Path(result.settings).parent
            root = Workspace(ws).root
            if folder == root / result.stage and folder.is_relative_to(root):
                gls_history = inspect_attempts(root, folder)
        activity = {}
        if name == "power_analysis" and show:
            from flexsoc.tasks.signoff.power_analysis.diagnostics import inspect_activity
            folder = Path(result.settings).parent
            root = Workspace(ws).root
            if folder == root / result.stage and folder.is_relative_to(root):
                activity = inspect_activity(root, result.details)
        if as_json:
            document = result.as_dict()
            if observed:
                document["observed_attempt"] = observed
            if gls_history:
                document["observed_attempts"] = gls_history
            if activity:
                document["observed_activity"] = activity
            click.echo(json.dumps(document, indent=2, sort_keys=True))
        else:
            compact = rich_output()
            settings_path = Path(result.settings)
            depth = len(Path(result.stage).parts)
            root = settings_path.parents[depth] if (compact and settings_path.is_absolute()
                                                    and len(settings_path.parents) > depth) else None
            if compact:
                click.echo(render_stage_status(name, result, root))
            else:
                click.echo(render_table(name.upper(), ("Field", "Value"), (
                    ("Stage", result.stage), ("Status", result.status), ("Settings", result.settings),
                    ("Authored freshness", result.authored), ("Result freshness", result.freshness),
                    ("Result integrity", result.integrity), ("Reason", result.details.get("reason", "—")))))
            if name == "signoff" and result.details:
                click.echo(render_table("Analyses", ("Analysis", "Status", "Freshness", "Reason"),
                    ((key, item["status"], item["freshness"], item.get("reason", "—"))
                     for key, item in result.details.items() if key in ANALYSES)))
                comparison = result.details.get("comparison", {})
                if comparison.get("rows"):
                    click.echo(render_table("Timing evolution", ("Corner", "Check", "Metric", "Post-Syn", "Post-Impl", "Delta"),
                        ((r["corner"], r["mode"], r["metric"], f"{r['post_syn']:.6g}", f"{r['post_impl']:.6g}", f"{r['delta']:+.6g}")
                         for r in comparison["rows"])))
                    click.echo(comparison["semantics"])
                elif comparison:
                    click.echo("Timing comparison unavailable: " + comparison.get("reason", "no compatible corner results"))
            if name == "sta" and result.details.get("corners"):
                render_sta(result.details, show=show, root=root)
            elif name not in ("signoff", "sta") and action not in ("setup", "validate"):
                render_qor(name, result.details, show=show, root=root)
            if observed:
                render_impl_diagnostics(observed)
            if gls_history:
                render_gls_diagnostics(gls_history)
            if activity:
                render_activity_diagnostics(activity)
        if produce and result.status not in ("GENERATED", "COMPLETE", "PASS", "REVIEW"):
            ctx.exit(1)
    if name not in ("syn", "impl"):
        command.params.append(click.Option(["--stage"], type=click.Choice(("post_syn", "post_impl")), default="post_syn", show_default=True,
                                           help="Netlist abstraction; remembered across signoff commands."))
    if name in ("gls", "power_analysis", "fusion", "signoff"):
        command.params.append(click.Option(["--test"], default="smoke", show_default=True,
                                           help="Select one authored gate-level workload; remembered across compatible stages."))
    if name != "signoff":
        command.params.extend([click.Option(["--new-attempt"], is_flag=True, help="Preserve the current attempt; remember this run-only policy."),
                               click.Option(["--reuse"], is_flag=True, help="Reuse a current successful result; otherwise execute. Remember this run-only policy." )])
    if name == "signoff":
        command.params = [p for p in command.params if p.name not in ("setup", "validate", "produce")]
        # The callback still receives explicit false values for removed production options.
        original = command.callback
        def read_only(*args, **kwargs):
            """Dispatch the aggregate with no production flags."""
            return original(*args, setup=False, validate=False, produce=False, **kwargs)
        command.callback = read_only
    return command


class ASICCLI:
    """Adapt a concrete ASIC Click command to the root dispatch contract."""

    def run(self, argv: list[str]) -> int:
        """Preserve the Click exit status and diagnostics."""
        try:
            code = self.command.main(args=argv, prog_name=f"fx {self.command.name}", standalone_mode=False)
            return int(code) if isinstance(code, int) else 0
        except click.ClickException as exc:
            exc.show(file=sys.stderr)
            return exc.exit_code
        except click.exceptions.Exit as exc:
            return exc.exit_code
