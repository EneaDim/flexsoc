"""Run isolated synthesis, timing and power exploration through public stage APIs."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from pathlib import Path
import shutil
import sys
import time
from typing import Callable, ContextManager

from flexsoc.api.syn import SynAPI, SynRequest
from flexsoc.api.signoff.sta import StaAPI, StaRequest
from flexsoc.api.signoff.power_estimate import PowerEstimateAPI, PowerEstimateRequest
from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.asic import number, write_json
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.pdk.views import absolute_path, accepted_technology, executable
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES
from flexsoc.tasks.syn.algorithms import SYNTHESIS_PROFILES
from flexsoc.exploration.report import current, hierarchy_for_trial, summarize_trial, write_report


def require_source_configuration(source: Path) -> None:
    """Reject an uninitialized source before resolving scopes or creating trial output."""
    store = EvidenceStore(source)
    config = store.checked_file(f"{store.workspace.metadata.name}/settings.json")
    if not config.is_file():
        raise FileNotFoundError(f"PPA source workspace is not initialized: {source}\n"
                                f"Missing: {config}\n"
                                "Select an existing prepared workspace with --ws or FLEXSOC_WS. "
                                "For an example, run scripts/run_ip_flow.py --profile single --flow rtl "
                                "--itf tlul --run NEW_PATH, then prepare PDK and SYN settings. "
                                "PPA does not initialize or accept source inputs automatically.")


def accepted_snapshot(source: Path, interface: str, project: Path) -> tuple[dict, tuple, dict]:
    """Collect only accepted and recorded prerequisite bytes, excluding old attempts."""
    require_source_configuration(source)
    store = EvidenceStore(source)
    closure = Filelist(source, interface, project).inspect()
    if closure.status != "CLEAN":
        raise ValueError(f"RTL filelist is {closure.status}; inspect or run fx flist --run --itf {interface} explicitly")
    required = {f"design/rtl/flist/{interface}": "RECORDED",
                f"design/rtl/sdc/{interface}": "ACCEPTED", "pdk": "ACCEPTED",
                f"syn/{interface}": "ACCEPTED"}
    guidance = {f"design/rtl/flist/{interface}": f"fx flist --run --itf {interface}",
                f"design/rtl/sdc/{interface}": f"fx sdc --validate --itf {interface}",
                "pdk": "fx pdk --setup --name PDK, then fx pdk --validate",
                f"syn/{interface}": f"fx syn --setup --itf {interface}, then fx syn --validate --itf {interface}"}
    inventory = {}
    for key, state in required.items():
        entry = store.inspect_one(key)
        if (entry.state, entry.freshness, entry.integrity) != (state, "CLEAN", "VERIFIED"):
            raise ValueError(f"{key}: expected {state}/CLEAN/VERIFIED; got "
                             f"{entry.state}/{entry.freshness}/{entry.integrity}. "
                             f"Review inputs before explicitly running {guidance[key]}.")
        for name, digest in {**entry.inputs, **entry.outputs}.items():
            if name in inventory and inventory[name] != digest:
                raise ValueError(f"inconsistent source evidence: {name}")
            inventory[name] = digest
        for path in (entry.record, entry.record.with_suffix(".sha256")):
            inventory[path.relative_to(source).as_posix()] = store.sha256(path)
    # Include explicitly empty local include roots so relocated filelists remain valid.
    includes = tuple(Path(line.removeprefix("+incdir+")) for line in closure.native_lines
                     if line.startswith("+incdir+"))
    directories = tuple(p.relative_to(source) for p in includes if p.is_relative_to(source))
    cfg = store.read_json(store.checked_file(f"syn/{interface}/settings.json"))
    if not {"profile", "parameters", "strategy", "repair_jobs"} <= cfg.keys():
        raise ValueError("unsupported source SYN settings")
    return inventory, directories, cfg


def copy_snapshot(source: Path, target: Path, inventory: dict, directories: tuple) -> None:
    """Copy only known regular inputs and verify bytes before any producer is invoked."""
    target.mkdir(parents=True, exist_ok=False)
    original = EvidenceStore(source)
    copy = EvidenceStore(target)
    for name, digest in sorted(inventory.items()):
        src, dst = original.checked_file(name), copy.checked_file(name)
        if not src.is_file() or original.sha256(src) != digest:
            raise ValueError(f"source changed during exploration: {name}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        if copy.sha256(dst) != digest:
            raise ValueError(f"snapshot mismatch: {name}")
    for path in directories:
        copy.checked_file(path.as_posix()).mkdir(parents=True, exist_ok=True)


def stage(api, request_type, common: dict, settings: Path, values: dict) -> dict:
    """Run one explicitly configured stage through its public API lifecycle."""
    api.execute(request_type(action="setup", **common))
    write_json(settings, values)
    api.execute(request_type(action="validate", **common))
    return api.execute(request_type(action="run", **common)).as_dict()


def run_trial(work: Path, project: Path, interface: str, profile: str, settings: dict,
              activity: float, duty: float, path_limit: int, *,
              stage_progress: Callable[[str, str], ContextManager[None]] | None = None) -> dict:
    """Execute independent stage requests with optional caller-owned observation scopes."""
    common = {"run_dir": work, "project_root": project, "interface": interface}
    base = work / "signoff/post_syn" / interface
    results = {"power": {}}
    calls = [("syn", SynAPI, SynRequest, work / "syn" / interface / "settings.json",
              {**settings, "profile": profile}),
             ("sta", StaAPI, StaRequest, base / "sta/settings.json",
              {"sdf": False, "path_limit": path_limit}),
             ("vectorless", PowerEstimateAPI, PowerEstimateRequest, base / "power_estimate/settings.json",
              {"activity": activity, "duty": duty, "instance_power": True})]
    for key, api, req, file, values in calls:
        start = time.monotonic()
        if key != "syn" and not (current(results["syn"]) and results["syn"]["status"] == "GENERATED"):
            result = {"status": "NOT_RUN", "details": {"reason": "No current generated netlist"}}
        else:
            try:
                with stage_progress(profile, key) if stage_progress is not None else nullcontext():
                    result = stage(api(), req, common, file, values)
            except (OSError, RuntimeError, ValueError) as exc:
                result = {"status": "FAIL", "details": {"reason": str(exc)}}
        result["elapsed_s"] = time.monotonic() - start
        if key == "vectorless":
            results["power"][key] = result
        else:
            results[key] = result
        print(f"{profile} / {key}: {result['status']}", flush=True)
    return results


def explore(source: Path, output: Path, project: Path, interface: str, profiles: tuple[str, ...],
            activity: float, duty: float, path_limit: int, *,
            stage_progress: Callable[[str, str], ContextManager[None]] | None = None) -> dict:
    """Create independent candidates and optionally observe each executed stage."""
    source, output, project = Workspace(source).root, Workspace(output).root, Workspace(project).root
    if output.is_relative_to(source) or source.is_relative_to(output) or output.is_relative_to(project):
        raise ValueError("output must be a new independent directory outside workspace and repository")
    for path in (source, output, project):
        absolute_path(str(path))
    if interface not in IP_INTERFACES:
        raise ValueError("unsupported ASIC interface")
    if not profiles or len(set(profiles)) != len(profiles) or not set(profiles) <= set(SYNTHESIS_PROFILES):
        raise ValueError("select unique supported ABC profiles")
    number(activity, "activity", 0, 1)
    number(duty, "duty", 0, 1)
    if not 1 <= path_limit <= 1000:
        raise ValueError("path limit must be from 1 to 1000")
    inventory, directories, settings = accepted_snapshot(source, interface, project)
    store = EvidenceStore(source)
    tech = accepted_technology(store)
    # Fail before creating output if the basic native prerequisites are missing.
    for name in ("yosys", "sta", *(("openroad", "make") if settings["strategy"] == "electrical" else ())):
        executable(name)
    output.mkdir(parents=True, exist_ok=False)
    snapshot = output / "inputs"
    copy_snapshot(source, snapshot, inventory, directories)
    if Filelist(snapshot, interface, project).inspect().status != "CLEAN":
        raise ValueError("relocated filelist is not current")
    technology = accepted_technology(EvidenceStore(snapshot))
    if technology.inventory() != tech.inventory():
        raise ValueError("technology changed during snapshot")
    report = {"schema": 1, "interface": interface, "pdk": tech.name,
              "timing_corners": list(tech.timing_corners), "setup_power_corner": tech.setup_corner,
              "source": str(source), "source_inventory": inventory, "parameters": settings["parameters"],
              "clock_domains": store.read_json(Workspace(snapshot).metadata / "settings.json").get("clock_domains", []),
              "strategy": settings["strategy"], "profiles": list(profiles),
              "power_scenarios": [{"id": "vectorless", "kind": "primary_input_assumption",
                                   "activity": activity, "duty": duty, "corner": tech.setup_corner}],
              "trials": []}
    write_report(output, report)
    provenance = {}
    for profile in profiles:
        work = output / "trials" / profile
        copy_snapshot(snapshot, work, inventory, directories)
        results = run_trial(work, project, interface, profile, settings, activity, duty, path_limit,
                            stage_progress=stage_progress)
        row = summarize_trial(profile, results, tuple(tech.timing_corners))
        # Different candidate netlists are expected; external inputs/tools are not.
        for key, result in (("syn", results["syn"]), ("sta", results["sta"]),
                            ("vectorless", results["power"]["vectorless"])):
            if not current(result):
                continue
            external = result.get("details", {}).get("external")
            if not external or (key in provenance and provenance[key] != external):
                row["valid"] = row["feasible"] = False
                row["diagnostics"]["provenance"] = f"{key}: external provenance differs across trials"
                if key == "vectorless":
                    row["power_scenarios"][key]["valid"] = False
            else:
                provenance[key] = external
        scenario = row["power_scenarios"]["vectorless"]
        if scenario["valid"] and (scenario["kind"], scenario["corner"], scenario["activity"], scenario["duty"]) != (
                "primary_input_assumption", tech.setup_corner, activity, duty):
            scenario["valid"] = False
            scenario["reason"] = "Power context differs from the requested scenario"
        try:
            row["hierarchy"] = hierarchy_for_trial(work, results, tech.liberty, row)
        except (OSError, ValueError, KeyError) as exc:
            row["hierarchy"] = {"method": "unavailable", "reason": str(exc)}
        row["elapsed_s"] = sum(results[key]["elapsed_s"] for key in ("syn", "sta")) + sum(
            r["elapsed_s"] for r in results["power"].values())
        # Raw public results retain all native artifact and external fingerprint provenance.
        write_json(work / "trial.json", results)
        row["result_path"] = f"trials/{profile}/trial.json"
        report["trials"].append(row)
        report["external_provenance"] = provenance
        write_report(output, report)
    return report


def exploration_status(result: dict, require_complete: bool = False) -> int:
    """Require a feasible candidate and, optionally, complete measurements for every trial."""
    trials = result["trials"]
    if require_complete:
        if [trial["profile"] for trial in trials] != result["profiles"]:
            return 1
        if not all(t["valid"] and t["power_scenarios"].get("vectorless", {}).get("valid") for t in trials):
            return 1
    return 0 if any(t["feasible"] and t["power_scenarios"].get("vectorless", {}).get("valid")
                    for t in trials) else 1


def main(argv: list[str] | None = None) -> int:
    """Parse one explicit exploration request and return a truthful process status."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--itf", choices=IP_INTERFACES, required=True)
    parser.add_argument("--profiles", nargs="+", choices=SYNTHESIS_PROFILES, default=list(SYNTHESIS_PROFILES))
    parser.add_argument("--activity", type=float, default=0.1)
    parser.add_argument("--duty", type=float, default=0.5)
    parser.add_argument("--path-limit", type=int, default=10)
    args = parser.parse_args(argv)
    try:
        result = explore(args.workspace, args.output, Path.cwd(), args.itf, tuple(args.profiles),
                         args.activity, args.duty, args.path_limit)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Exploration failed: {exc}", file=sys.stderr)
        return 2
    print(f"Report: {args.output / 'index.html'}")
    # Report generation is separate from finding a feasible, measured PPA candidate.
    return exploration_status(result)


if __name__ == "__main__":
    raise SystemExit(main())
