"""Run explicit FlexSoC IP workflows through the public fx CLI.

All authored profiles use the shared Cocotb/Verilator runtime.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import shlex
import shutil
import time
import subprocess
import sys
from pathlib import Path


INTERFACES = ("reg_iface", "tlul", "axi_lite")


FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures"


def fixture_settings(profile: str, *, name: str | None = None) -> dict:
    """Read authored fixture metadata; rename the IP only for isolated tests."""
    path = FIXTURES / profile / "config/settings.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if name is not None and name != data["name"]:
        data = json.loads(json.dumps(data).replace(data["name"], name))
    return data


def fixture_languages(profile: str, requested: tuple[str, ...] | None = None) -> tuple[str, ...]:
    """Select complete authored model/test pairs, optionally filtering available languages."""
    top = fixture_settings(profile)["name"]
    root = FIXTURES / profile
    available = []
    for language, extension in (("python", ".py"), ("c", ".c"), ("octave", ".m")):
        model = root / "design/model" / (top + "_model" + extension)
        tests = root / "dv/model" / (top + "_model_tests" + extension)
        if model.is_file() != tests.is_file():
            raise ValueError(f"fixture {profile} has incomplete authored {language} model/test pair")
        if model.is_file() and (requested is None or language in requested):
            available.append(language)
    if not available:
        raise ValueError(f"fixture {profile} has no selected authored model/test pairs")
    return tuple(available)


def verification_interfaces(profile: str) -> dict:
    """Return the authored fixture verification interface metadata."""
    return fixture_settings(profile)["verification_interfaces"]


def seed_fixture(run: Path, profile: str, *sections: str, name: str | None = None,
                 languages: tuple[str, ...] = ("python",),
                 scaffold_hashes: dict[Path, str] | None = None) -> None:
    """Copy authored inputs; language selection limits test entry points, not helpers."""
    from flexsoc.tasks.core.evidence.sources import authored_files, model_files, spec_files
    source = FIXTURES / profile
    original = fixture_settings(profile)["name"]
    target_name = name or original
    if not sections:
        raise ValueError("fixture sections must be selected explicitly")
    allowed = {"spec", "design/model", "dv/model", "design/rtl/csr", "design/rtl/core", "dv/rtl/functional", "dv/rtl/formal"}
    replaced = set()
    for section in sections:
        if section not in allowed:
            raise ValueError(f"unknown authored fixture section: {section}")
        root = source / section
        if section in {"design/model", "dv/model"}:
            paths = model_files(root)
            if section == "dv/model":
                # Preserve mixed-language helpers and opaque data. Only the
                # conventional native test entry points activate runners.
                unselected = {root / f"{original}_model_tests{suffix}"
                              for language, suffix in (("python", ".py"), ("c", ".c"), ("octave", ".m"))
                              if language not in languages}
                paths = tuple(path for path in paths if path not in unselected)
        elif section == "spec":
            paths = spec_files(root)
        else:
            paths = authored_files(root, None)
        for path in paths:
            if path.suffix == ".pyc":
                continue
            relative = path.relative_to(source)
            destination = run / str(relative).replace(original, target_name)
            destination.parent.mkdir(parents=True, exist_ok=True)
            content = path.read_bytes()
            # Rename identifiers in known textual sources only. Opaque
            # documents and binary datasets are copied byte for byte.
            if original != target_name and (path.suffix in {
                    ".py", ".c", ".h", ".m", ".sv", ".svh", ".json", ".yaml", ".yml", ".hjson",
                    ".toml", ".txt", ".csv", ".md", ".sdc", ".tcl", ".sh", ".mk"}
                    or path.name == "Makefile"):
                content = content.decode("utf-8").replace(original, target_name).replace(
                    original.upper(), target_name.upper()).encode("utf-8")
            if any(part.is_symlink() for part in (destination, *destination.parents)):
                raise ValueError(f"unsafe fixture destination: {destination}")
            if destination.exists():
                current = destination.read_bytes()
                if current != content:
                    if (scaffold_hashes or {}).get(destination) != hashlib.sha256(current).hexdigest():
                        raise FileExistsError(f"refusing to overwrite authored source: {destination}")
                    destination.write_bytes(content)
                replaced.add(destination)
                continue
            destination.write_bytes(content)
    # Generic starter scenarios may have no corresponding authored scenario.
    # Remove only files proved to have been created by this invocation of setup.
    for path, digest in (scaffold_hashes or {}).items():
        if path not in replaced:
            if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError(f"scaffold changed before fixture edit: {path}")
            # Keep shared testbench support and FORMAL setup defaults. These
            # are required alongside authored fixture sources, not placeholders.
            if (path.is_relative_to(run / "dv/rtl/functional/support")
                    or path == run / "dv/rtl/formal/formal.json"):
                continue
            path.unlink()


class IPFlowRunner:
    """Run explicit fixture workflows with invocation-local measurements."""

    def __init__(self):
        """Keep each workflow independent of other runners and CLI preferences."""
        from flexsoc.executors.process import ProcessRunner
        self.processes = ProcessRunner()
        self.steps: list[dict] = []
        self.deferred_analyses: list[str] = []
        self.jobs: int | None = None

    def run_cli(self, run: Path, *args: object, check: bool = True, capture: bool = False):
        """Execute a real fx process and measure its workspace changes and elapsed time."""
        from flexsoc.executors.process import snapshot_files, written_sizes
        command = ["fx", *(str(arg) for arg in args), "--isolated"]
        print("+", shlex.join(command), flush=True)
        before = snapshot_files(run)
        start = time.monotonic()
        code = None
        try:
            env = os.environ.copy()
            env["FLEXSOC_WS"] = str(run.resolve())
            if self.jobs is not None:
                env["FLEXSOC_JOBS"] = str(self.jobs)
            result = self.processes.run(command, check=False, capture_output=capture, text=True, env=env)
            code = result.returncode
            if check:
                result.check_returncode()
            return result
        finally:
            self.steps.append({"command": command, "workspace": str(run.resolve()), "exit_code": code,
                "elapsed_seconds": time.monotonic() - start,
                **written_sizes(before, snapshot_files(run))})


    def execute(self, run: Path, *args: object) -> None:
        """Run exactly one public CLI command and stop if that command fails."""
        self.run_cli(run, *args)


    def workflow_summary(self, run: Path, profile: str, flow: str, started: float, success: bool) -> None:
        """Publish a measured summary even when a real workflow stops early."""
        from flexsoc.interfaces.cli.output import render_table, format_bytes, render_completion
        from flexsoc.executors.process import snapshot_files
        status = "FAILED" if not success else "PARTIAL" if self.deferred_analyses else "COMPLETED"
        data = {"profile": profile, "flow": flow, "status": status,
                "deferred_analyses": self.deferred_analyses,
                "elapsed_seconds": time.monotonic() - started, "steps": self.steps,
                "workspace_bytes": sum(item[0] for item in snapshot_files(run).values())}
        groups = {}
        for step in self.steps:
            command = step["command"]
            key = command[1] + " " + command[2]
            group = groups.setdefault(key, {"count": 0, "failed": 0, "seconds": 0., "bytes": 0, "build": 0})
            group["count"] += 1
            group["failed"] += step["exit_code"] != 0
            group["seconds"] += step["elapsed_seconds"]
            group["bytes"] += step["written_bytes"]
            group["build"] += step["build_written_bytes"]
        print(render_table("FlexSoC workflow summary", ("Stage / action", "Calls", "Outcome", "Elapsed", "Artifacts written", "Build written"), [
            (key, value["count"], f"{value['failed']} FAILED" if value["failed"] else "EXIT 0",
             f"{value['seconds']:.3f} s", format_bytes(value["bytes"]), format_bytes(value["build"]))
            for key, value in groups.items()]))
        paths = [("Workspace", run)]
        if (run / ".fx/settings.json").is_file():
            path = run / ".fx/workflow_summary.json"
            if path.is_symlink():
                raise ValueError(f"unsafe workflow summary: {path}")
            path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            paths.append(("Measurements", path.relative_to(run)))
        rows = [("Elapsed", f"{data['elapsed_seconds']:.3f} s"),
                ("Workspace size", format_bytes(data["workspace_bytes"])),
                ("CLI calls", len(self.steps)),
                ("Successful calls", sum(step["exit_code"] == 0 for step in self.steps))]
        if self.deferred_analyses:
            rows.append(("Coverage", "PARTIAL — selected stages deferred; not L3/L4 qualification"))
            rows.append(("Deferred analyses", ", ".join(self.deferred_analyses)))
        simulations = [step for step in self.steps if step["command"][1:3] == ["rtest", "--run"]]
        if simulations:
            passed = sum(step["exit_code"] == 0 for step in simulations)
            rows.append(("RTL calls succeeded", f"{passed}/{len(simulations)} attempted"))
        title = f"{flow}/{profile}"
        if self.deferred_analyses:
            title += " (selected stages only)"
        print(render_completion(title, success, rows, paths=paths))

    def author_fixture(self, run: Path, profile: str, section: str, stage: str,
                       languages: tuple[str, ...] = ("python",)) -> None:
        """Demonstrate the actual setup/edit lifecycle using an unmodified new scaffold."""
        root = run / section
        before = set(root.rglob("*")) if root.exists() else set()
        if section in {"design/model", "dv/model"}:
            for language in languages:
                self.execute(run, stage, "--setup", "--lang", language)
        else:
            self.execute(run, stage, "--setup")
        created = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                   for path in root.rglob("*") if path not in before and path.is_file()
                   and not path.is_symlink() and "__pycache__" not in path.parts}
        seed_fixture(run, profile, section, languages=languages, scaffold_hashes=created)



    def configure(self, run: Path, profile: str, period_ns: float | None = None) -> None:
        """Initialize a workspace from authored fixture configuration."""
        config = fixture_settings(profile)
        self.execute(run, "config", "--init", "--ws", run, "--name", config["name"], "--version", config["version"])
        for domain in config["clock_domains"]:
            if period_ns is not None:
                domain.setdefault("period_ns", period_ns)
        settings = run / ".fx/settings.json"
        settings.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
        self.execute(run, "config", "--validate")


    def run_l1(self, run: Path, profile: str, languages: tuple[str, ...] = ("python",), *, interface: str = "all") -> None:
        """Accept fixture-authored functional inputs and qualify L1."""
        for section, stage in (("spec", "spec"), ("design/model", "model"), ("dv/model", "mtest")):
            self.author_fixture(run, profile, section, stage, languages)
            self.execute(run, stage, "--validate")
        self.execute(run, "mtest", "--run")
        self.execute(run, "trace", "--run")
        self.execute(run, "qualify", "--level", "L1", "--itf", interface, "--run")
        self.require_qualification(run, "L1", interface)


    def run_rtl(self, run: Path, profile: str, lint: bool = False, *,
                cdc: bool = False, rdc: bool = False, interfaces: tuple[str, ...] = INTERFACES) -> None:
        """Run RTL producers and selected structural analyses in dependency order."""
        self.author_fixture(run, profile, "design/rtl/csr", "csr")
        self.execute(run, "csr", "--validate")
        for action in ("--rtl", "--sw", "--doc", "--export", "--py"):
            self.execute(run, "csr", action)
        self.author_fixture(run, profile, "design/rtl/core", "rtl")
        self.execute(run, "rtl", "--validate")
        for interface in interfaces:
            self.execute(run, "rtl", "--top", "--itf", interface)
            self.execute(run, "flist", "--run", "--itf", interface)
            self.execute(run, "graph", "--run", "--itf", interface)
            self.execute(run, "graph", "--validate", "--itf", interface)
            self.execute(run, "sdc", "--run", "--itf", interface)
            self.execute(run, "sdc", "--validate", "--itf", interface)
            if lint:
                self.execute(run, "lint", "--run", "--tool", "slang", "--itf", interface)
                self.execute(run, "lint", "--validate", "--tool", "slang", "--itf", interface)
            for stage, enabled in (("cdc", cdc), ("rdc", rdc)):
                if enabled:
                    self.execute(run, stage, "--run", "--itf", interface)
                    self.execute(run, stage, "--validate", "--itf", interface)


    def run_dv(self, run: Path, profile: str, *, simulate: bool,
               coverage: bool = False, interfaces: tuple[str, ...] = INTERFACES) -> None:
        """Prepare DV, optionally run real simulations and merge coverage."""
        for interface in interfaces:
            self.execute(run, "tb", "--setup", "--itf", interface)
            self.execute(run, "tb", "--validate", "--itf", interface)
        self.author_fixture(run, profile, "dv/rtl/functional", "rtest")
        self.execute(run, "rtest", "--validate")
        if not simulate:
            return
        catalogue = json.loads(self.run_cli(run, "rtest", "--show", "--json", capture=True).stdout)
        scenarios = catalogue["tests"]
        if not scenarios or set(catalogue["scenarios"]) != set(scenarios):
            raise ValueError("RTL Python scenario catalogue is empty or incomplete")
        if any(catalogue["scenarios"][name] != "CLEAN" for name in scenarios):
            raise ValueError("RTL Python scenarios are not all CLEAN")
        from flexsoc.interfaces.cli.output import render_progress_count
        failed = []
        completed = 0
        total = len(interfaces) * len(scenarios)
        for interface in interfaces:
            for scenario in scenarios:
                command = ["rtest", "--run", "--itf", interface, "--test", scenario]
                if coverage:
                    command.append("--coverage")
                if self.run_cli(run, *command, check=False).returncode:
                    failed.append(f"{interface}/{scenario}")
                completed += 1
                print(render_progress_count("RTL simulations", completed, total, len(failed)), flush=True)
        if failed:
            for case in failed:
                print(f"FAILED: {case}", file=sys.stderr)
            raise ValueError(f"{len(failed)} of {len(interfaces) * len(scenarios)} real RTL simulations failed")
        for interface in interfaces:
            self.execute(run, "trace", "--run", "--level", "L2", "--itf", interface)
        if coverage:
            for interface in interfaces:
                self.execute(run, "coverage", "--run", "--itf", interface)
                self.execute(run, "coverage", "--validate", "--itf", interface)


    def run_asic(self, run: Path, profile: str, interface: str, test: str,
                 period_ns: float | None = None, pdk: str = "nangate45", *,
                 skip_eqy: bool = False, physical: dict | None = None,
                 syn_profile: str | None = None, syn_strategy: str | None = None,
                 stop_after: str = "post_impl") -> None:
        """Run selected ASIC stages, reusing current results; deferred proofs remain unqualified."""
        if stop_after not in ("post_syn", "post_impl"):
            raise ValueError("unsupported ASIC stop point")
        self.deferred_analyses = []
        abstractions = (("syn", "post_syn"), ("impl", "post_impl"))
        analyses = ("sta", "power_estimate", "gls", "power_analysis", "fusion", "eqy")
        if skip_eqy:
            self.deferred_analyses = [f"signoff/{stage}/{interface}/eqy"
                                      for _, stage in abstractions if stage == "post_syn" or stop_after == "post_impl"]
            print("EQY explicitly deferred in the selected abstraction(s); partial technical flow.", flush=True)
        if stop_after == "post_syn":
            self.deferred_analyses.extend([f"impl/{interface}",
                *(f"signoff/post_impl/{interface}/{name}" for name in analyses)])
            abstractions = abstractions[:1]
            print("Stopping after post-synthesis analyses; IMPL and post-implementation analyses deferred.", flush=True)
        from flexsoc.tasks.core.evidence.store import EvidenceStore
        from flexsoc.tasks.dv.rtl.functional.scenario import load_scenario
        from flexsoc.tasks.core.pdk.views import accepted_technology
        from flexsoc.tasks.core.asic import write_json

        if not run.exists():
            self.configure(run, profile, period_ns)
            self.run_l1(run, profile, ("python",), interface=interface)
            if profile == "fsm":
                for section in ("design/rtl/fsm", "dv/rtl/functional"):
                    shutil.copytree(FIXTURES / profile / section, run / section, dirs_exist_ok=True)
                self.execute(run, "fsm", "--validate", "--name", "controller")
                self.execute(run, "fsm", "--run", "--name", "controller", "--publish-rtl", "--publish-dv")
                self.execute(run, "rtl", "--validate")
                for command, action in (("rtl", "--top"), ("flist", "--run"),
                                        ("graph", "--run"), ("graph", "--validate"),
                                        ("sdc", "--run"), ("sdc", "--validate")):
                    self.execute(run, command, action, "--itf", interface)
                self.execute(run, "tb", "--setup", "--itf", interface)
                self.execute(run, "tb", "--validate", "--itf", interface)
                self.execute(run, "rtest", "--validate")
            else:
                self.run_rtl(run, profile, interfaces=(interface,))
                self.run_dv(run, profile, simulate=False, interfaces=(interface,))
            self.execute(run, "rtest", "--run", "--itf", interface, "--test", test, "--waves")
        else:
            self.require_identity(run, profile)
        store = EvidenceStore(run)
        scenario_dir = run / "dv/rtl/functional/scenarios"
        scenario = load_scenario(scenario_dir, test, seed=1)
        for key in ("dv/rtl/functional", f"dv/rtl/functional/scenario/{test}",
                    f"dv/rtl/tb/{interface}/cocotb"):
            entry = store.inspect_one(key)
            if (entry.state, entry.freshness, entry.integrity) != ("ACCEPTED", "CLEAN", "VERIFIED"):
                raise ValueError(f"{key} not accepted; complete the explicit RTL/DV prerequisites before resuming")
        pdk_settings = run / "pdk/settings.json"
        if not pdk_settings.exists():
            self.execute(run, "pdk", "--setup", "--name", pdk)
            self.execute(run, "pdk", "--validate")
        elif store.read_json(pdk_settings).get("pdk") != pdk:
            raise ValueError("existing PDK differs from --pdk; edit and validate explicitly")
        accepted_technology(store)
        # Old native records seal their paths and producer hashes. Do not relabel them.
        for old, new in (("synthesis", "syn"), ("implementation", "impl")):
            if (run / old / interface / "settings.json").exists() and not (run / new / interface / "settings.json").exists():
                raise ValueError(f"Copy authored {old}/{interface}/settings.json to {new}/{interface}/settings.json and validate; see the ASIC guide")
        failed_signoff = []
        # The runner owns ordering; no analysis invokes another analysis or a hidden producer.
        operations = []
        for producer, abstraction in abstractions:
            operations.append((producer, f"{producer}/{interface}", ()))
            for name in analyses:
                if skip_eqy and name == "eqy":
                    continue
                path = f"signoff/{abstraction}/{interface}/{name}"
                scope = ("--stage", abstraction)
                if name in ("gls", "power_analysis", "fusion"):
                    path += f"/{test}"
                    scope += ("--test", test)
                operations.append((name, path, scope))
        for command, stage, scope in operations:
            settings = run / stage / "settings.json"
            if not settings.exists():
                self.execute(run, command, "--setup", "--itf", interface, *scope)
                if command == "syn":
                    authored = store.read_json(settings)
                    authored["parameters"] = scenario.rtl_parameters
                    if syn_profile is not None:
                        authored["profile"] = syn_profile
                    if syn_strategy is not None:
                        authored["strategy"] = syn_strategy
                    if self.jobs is not None:
                        from flexsoc.executors.resources import limit_workers
                        authored["repair_jobs"] = limit_workers(self.jobs)
                    write_json(settings, authored)
                if command == "impl" and physical:
                    write_json(settings, {**store.read_json(settings), **physical})
                self.execute(run, command, "--validate", "--itf", interface, *scope)
            elif command == "syn" and store.read_json(settings)["parameters"] != scenario.rtl_parameters:
                raise ValueError("existing synthesis specialization differs from selected workload")
            elif command == "syn" and syn_profile is not None and store.read_json(settings).get("profile") != syn_profile:
                raise ValueError("existing synthesis profile differs; edit and validate explicitly")
            elif command == "syn" and syn_strategy is not None and store.read_json(settings).get("strategy", "electrical") != syn_strategy:
                raise ValueError("existing synthesis strategy differs; edit and validate explicitly")
            elif command == "impl" and physical and any(store.read_json(settings).get(key) != value
                                                         for key, value in physical.items()):
                raise ValueError("existing physical settings differ; edit and validate explicitly")
            if command in analyses:
                result = self.run_cli(run, command, "--run", "--reuse", "--itf", interface, *scope, check=False)
                if result.returncode:
                    failed_signoff.append(stage)
            else:
                self.execute(run, command, "--run", "--reuse", "--itf", interface, *scope)
        if failed_signoff:
            raise ValueError("ASIC flow completed with unsuccessful analyses: " + ", ".join(failed_signoff))

    def inspect_json(self, run: Path, *args: object) -> dict:
        """Read an actual CLI Result, preserving diagnostics on command failure."""
        result = self.run_cli(run, *args, "--json", check=False, capture=True)
        if result.returncode:
            raise ValueError(f"{shlex.join(result.args)} failed: {result.stderr}\n{result.stdout}")
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{shlex.join(result.args)} returned invalid JSON: {result.stderr}\n{result.stdout[:1000]}") from exc
        if not isinstance(data, dict):
            raise ValueError("CLI did not return a Result object")
        return data

    def require_qualification(self, run: Path, level: str, interface: str) -> None:
        """Require a current qualification for exactly the requested scope."""
        data = self.inspect_json(run, "qualify", "--show", "--level", level, "--itf", interface)
        expected = set(INTERFACES if interface == "all" else (interface,))
        if (data.get("status") != "QUALIFIED" or data.get("level") != level
                or set(data.get("interfaces", ())) != expected):
            raise ValueError(f"{run}: {level}/{interface} qualification is not current: {data}")
        print(f"Qualification {level}/{interface}: QUALIFIED ({run})", flush=True)

    def require_identity(self, run: Path, profile: str) -> None:
        """Prevent a fixture workflow from operating on a different IP or version."""
        expected = fixture_settings(profile)
        data = self.inspect_json(run, "config", "--show")
        values = data.get("values", {})
        if (values.get("name"), values.get("version"), values.get("kind", "ip")) != (
                expected["name"], expected["version"], "ip"):
            raise ValueError(f"{run}: workspace identity does not match profile {profile}")

    def load_qualified(self, release: Path, restored: Path, level: str, interface: str) -> None:
        """Restore a verified release; HISTORICAL is not sufficient for this workflow."""
        result = self.inspect_json(restored, "package", "--load", release, "--ws", restored,
                                   "--level", level, "--itf", interface)
        if result.get("status") != "LOADED" or result.get("qualification") != "QUALIFIED":
            raise ValueError(f"{release}: load did not restore a current qualification: {result}")
        self.require_qualification(restored, "L1", interface)
        if level == "L2":
            self.require_qualification(restored, "L2", interface)

    def save_and_reload(self, run: Path, library: Path, name: str, version: str,
                        *, interface: str = "all") -> Path:
        """Save a qualified L1 checkpoint and return its independently restored workspace."""
        release = library / name / version
        restored = run.with_name(f"{run.name}_l1_reloaded")
        if release.exists() or restored.exists():
            raise FileExistsError(f"Release or restore destination exists: {release}, {restored}")
        self.execute(run, "package", "--save", "--level", "L1", "--itf", interface, "--library", library)
        self.load_qualified(release, restored, "L1", interface)
        return restored

    def run_formal(self, run: Path, profile: str, interface: str) -> None:
        """Prepare authored proof inputs, execute native CSR proofs and require eligibility."""
        self.author_fixture(run, profile, "dv/rtl/formal", "formal")
        self.execute(run, "formal", "--validate")
        self.execute(run, "formal", "--run", "--itf", interface, "--scope", "csr")
        self.execute(run, "formal", "--summary", "--itf", interface, "--scope", "csr", "--require-eligible")

    def close_reviews(self, run: Path, interfaces: tuple[str, ...], reason: str | None) -> None:
        """Require current closures; apply only explicitly authorized eligible decisions."""
        for interface in interfaces:
            for stage in ("cdc", "rdc"):
                data = self.inspect_json(run, stage, "--summary", "--itf", interface)
                state = data.get("review", {}).get("status")
                if (data.get("freshness"), data.get("integrity"), data.get("upstream")) != (
                        "CLEAN", "VERIFIED", "CLEAN") or data.get("technical_status") not in {"PASS", "REVIEW"}:
                    raise ValueError(f"{stage}/{interface}: result is not eligible for review closure")
                if state == "OPEN" and reason:
                    self.execute(run, stage, "--accept", "all", "-m", reason, "--itf", interface)
                self.execute(run, stage, "--summary", "--require-closed", "--itf", interface)

    def publish_l2(self, run: Path, profile: str, library: Path, interface: str,
                   *, reason: str | None = None, force: bool = False) -> Path:
        """Verify a candidate before publishing, then load the actual official release."""
        self.require_identity(run, profile)
        self.require_qualification(run, "L1", interface)
        interfaces = INTERFACES if interface == "all" else (interface,)
        name, version = (fixture_settings(profile)[key] for key in ("name", "version"))
        # Never reuse a candidate or restored workspace from an earlier attempt.
        candidate_library = run.with_name(f"{run.name}_candidate_library")
        candidate_check = run.with_name(f"{run.name}_candidate_check")
        restored = run.with_name(f"{run.name}_l2_reloaded")
        release = library / name / version
        candidate = candidate_library / name / version
        if any(path.exists() or path.is_symlink() for path in (candidate_library, candidate_check, restored)):
            raise FileExistsError("candidate or restored workspace already exists; preserve or move it explicitly")
        if library == candidate_library or library.is_relative_to(candidate_library):
            raise ValueError("release and candidate libraries must be independent")
        if release.exists() and not force:
            raise FileExistsError(f"release already exists: {release}; use --force to authorize replacement")
        self.close_reviews(run, interfaces, reason)
        self.execute(run, "formal", "--summary", "--itf", interface, "--scope", "csr", "--require-eligible")
        self.execute(run, "qualify", "--run", "--level", "L2", "--itf", interface)
        self.require_qualification(run, "L2", interface)
        self.execute(run, "package", "--save", "--level", "L2", "--itf", interface,
                     "--library", candidate_library)
        self.load_qualified(candidate, candidate_check, "L2", interface)
        # Package owns verification and atomic replacement of an existing release.
        command = ["package", "--save", "--level", "L2", "--itf", interface, "--library", library]
        if force:
            command.append("--force")
        self.execute(run, *command)
        if (candidate / ".fx/manifest.json").read_bytes() != (release / ".fx/manifest.json").read_bytes():
            raise ValueError("published release differs from the verified candidate")
        self.load_qualified(release, restored, "L2", interface)
        self.execute(restored, "evidence", "--summary")
        return restored

    def check_restored(self, run: Path, profile: str, interface: str, scenario: str | None) -> None:
        """Resume a loaded L2 workspace using real Model Tests, Lint and RTL simulation."""
        self.require_identity(run, profile)
        self.require_qualification(run, "L1", interface)
        self.require_qualification(run, "L2", interface)
        interfaces = INTERFACES if interface == "all" else (interface,)
        self.close_reviews(run, interfaces, None)
        self.execute(run, "formal", "--summary", "--itf", interface, "--scope", "csr", "--require-eligible")
        test = scenario or ("reset_defaults" if profile == "ethernet" else "smoke")
        # A check deliberately changes only the restored working copy, not the library.
        self.execute(run, "mtest", "--run")
        self.execute(run, "mtest", "--show")
        if (profile, test) in {("single", "impulse_response"), ("multi", "interpolation"), ("ethernet", "gmii_pad_1000")}:
            # A new Model execution has a new seal, even for deterministic data.
            self.execute(run, "rtest", "--validate")
        for selected in interfaces:
            self.execute(run, "lint", "--run", "--tool", "slang", "--itf", selected)
            self.execute(run, "lint", "--show", "--tool", "slang", "--itf", selected)
            self.execute(run, "rtest", "--run", "--test", test, "--coverage", "--itf", selected)
            self.execute(run, "rtest", "--show", "--test", test, "--itf", selected)
            self.execute(run, "coverage", "--run", "--itf", selected)
            self.execute(run, "coverage", "--validate", "--itf", selected)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Resolve tutorial defaults and reject incompatible options without writing a workspace."""
    parser = argparse.ArgumentParser(
        prog="run_ip_flow.py", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Develop, qualify, publish and check one authored IP using the public fx CLI.",
        epilog="""Flows:
  full     L1 Save/Load, then L2 development in the restored workspace (default).
  l1       Spec, Model, Model Tests, Trace, Qualification L1, Save/Load.
  l2       Continue from an existing qualified L1 workspace; includes Formal.
  rtl      CSR, RTL top, Filelist, Graph, SDC; optional structural checks.
  both     L1 and RTL groundwork in one development workspace.
  publish  Review closure, L2 qualification, candidate Save/Load, publish and Load.
  check    Load a published L2 release and rerun native verification.
  asic     Native ASIC technical flow; --stop-after post_syn defers physical stages;
           --skip-eqy explicitly defers equivalence proof.

Examples (from repository root, with .venv activated):
  python scripts/run_ip_flow.py --profile gpio --formal
  python scripts/run_ip_flow.py --profile uart --itf tlul --formal
  python scripts/run_ip_flow.py --profile multi --flow rtl --cdc --rdc
  python scripts/run_ip_flow.py --profile ethernet --flow l1
  python scripts/run_ip_flow.py --profile single --flow asic --itf tlul --run /path/to/run

Full does not automatically accept CDC/RDC reviews or publish L2.
Use --formal for CSR proof/cover; then --flow publish on the restored run.
Use --publish --release-library PATH with full for the complete lifecycle.
Provide --review-reason only for an explicitly reviewed scope; --force
is needed to replace an existing release. Check always uses a fresh run.
Each fx command is isolated; ASIC continues independent analyses after failures.
See scripts/readme.md.""")
    selection = parser.add_argument_group("Flow and fixture")
    selection.add_argument("--flow", choices=("full", "l1", "l2", "rtl", "both", "publish", "check", "asic"), default="full",
                           help="Execution scope (default: full)")
    selection.add_argument("--profile", choices=("single", "multi", "ethernet", "gpio", "rv_timer", "uart", "fsm"),
                           default="single", help="Authored IP fixture (default: single)")
    selection.add_argument("--itf", choices=("all", *INTERFACES), default="all",
                           help="Qualification scope and RTL interfaces (default: all)")
    selection.add_argument("--languages", nargs="+", choices=("python", "c", "octave"),
                           help="Model test languages (default: all authored pairs; DV needs Python)")
    paths = parser.add_argument_group("Workspace and L1 checkpoint")
    paths.add_argument("--run", type=Path, help="Workspace (existing for l2/publish; ASIC can resume; otherwise new)")
    paths.add_argument("--library", type=Path, help="L1 checkpoint library; L2 library for publish/check")
    publication = parser.add_argument_group("L2 publication and restoration")
    publication.add_argument("--publish", action="store_true", help="Complete full with L2 publish and native check")
    publication.add_argument("--release-library", type=Path, help="L2 destination for full --publish")
    publication.add_argument("--review-reason", help="Explicit engineering justification for eligible open reviews")
    publication.add_argument("--force", action="store_true", help="Authorize replacing a verified same-scope release")
    selection.add_argument("--pdk", choices=("nangate45", "sky130", "ihp-sg13g2"),
                           help="ASIC technology (default: nangate45)")
    publication.add_argument("--test", help="Scenario override (check, full --publish or asic)")
    selection.add_argument("--stop-after", choices=("post_syn", "post_impl"),
                           help="ASIC stop point (default: post_impl); post_syn never runs IMPL")
    selection.add_argument("--skip-eqy", action="store_true",
                           help="ASIC bring-up only: defer both EQY proofs; report partial coverage")
    resources = parser.add_argument_group("Native execution and ASIC exploration")
    resources.add_argument("--jobs", type=int, help="CPU worker budget for new native builds (default: FLEXSOC_JOBS or 2)")
    resources.add_argument("--core-utilization", type=float, help="Initial core utilization percent for a new ASIC workspace")
    resources.add_argument("--place-density", type=float, help="Explicit placement density for a new ASIC workspace")
    resources.add_argument("--routing-layer-adjustment", type=float, help="Explicit routing capacity reduction; omit for platform policy")
    resources.add_argument("--routing-iterations", type=int, help="Global routing congestion iteration budget")
    from flexsoc.tasks.syn.algorithms import SYNTHESIS_PROFILES
    resources.add_argument("--syn-profile", choices=SYNTHESIS_PROFILES, help="ABC optimization profile for new synthesis settings")
    resources.add_argument("--syn-strategy", choices=("logical", "electrical"), help="Explicit synthesis strategy for new settings")
    structural = parser.add_argument_group("RTL and structural analysis")
    structural.add_argument("--period-ns", type=float,
                            help="Missing clock period fallback (20 ns for ASIC; 10 ns for other RTL flows)")
    structural.add_argument("--lint", action="store_true", help="Slang lint (included in full)")
    structural.add_argument("--cdc", action="store_true", help="CDC (included in full; implies lint)")
    structural.add_argument("--rdc", action="store_true", help="RDC (included in full; implies lint)")
    verification = parser.add_argument_group("Functional and formal verification")
    dv_group = verification.add_mutually_exclusive_group()
    dv_group.add_argument("--dv-setup", action="store_true", help="Prepare/validate DV, without simulation")
    dv_group.add_argument("--dv", action="store_true", help="Run all authored Cocotb scenarios (included in full)")
    coverage_group = verification.add_mutually_exclusive_group()
    coverage_group.add_argument("--coverage", action="store_true", help="Instrument and merge coverage (requires simulation)")
    coverage_group.add_argument("--no-coverage", action="store_true", help="Disable default coverage in full")
    verification.add_argument("--formal", action="store_true", help="Run pinned CSR proof/cover and eligibility gate")
    args = parser.parse_args(argv)
    if args.jobs is not None and not 1 <= args.jobs <= 128:
        parser.error("--jobs must be in 1..128")
    for key, minimum, maximum in (("core_utilization", 1, 99), ("place_density", 0.01, 1),
                                  ("routing_layer_adjustment", 0, 0.95), ("routing_iterations", 1, 1000)):
        value = getattr(args, key)
        if value is not None and (args.flow != "asic" or not minimum <= value <= maximum):
            parser.error(f"--{key.replace('_', '-')} requires ASIC and a value in {minimum}..{maximum}")
    if (args.syn_profile is not None or args.syn_strategy is not None) and args.flow != "asic":
        parser.error("--syn-profile/--syn-strategy requires --flow asic")
    if args.languages and len(args.languages) != len(set(args.languages)):
        parser.error("--languages must not contain duplicates")
    publishing = args.flow == "publish" or args.publish
    if args.publish and (args.flow != "full" or args.release_library is None):
        parser.error("--publish requires --flow full and --release-library")
    if args.release_library is not None and not args.publish:
        parser.error("--release-library requires --publish")
    if (args.review_reason is not None or args.force) and not publishing:
        parser.error("--review-reason/--force requires publication")
    if args.review_reason is not None and not args.review_reason.strip():
        parser.error("--review-reason must be nonempty")
    if args.test and args.flow not in ("check", "asic") and not args.publish:
        parser.error("--test requires --flow check, asic or full --publish")
    if args.profile == "fsm" and args.flow != "asic":
        parser.error("FSM is supported by this runner only with --flow asic")
    if args.stop_after is not None and args.flow != "asic":
        parser.error("--stop-after requires --flow asic")
    if args.stop_after == "post_syn" and any(getattr(args, key) is not None for key in (
            "core_utilization", "place_density", "routing_layer_adjustment", "routing_iterations")):
        parser.error("physical options require --stop-after post_impl")
    if args.skip_eqy and args.flow != "asic":
        parser.error("--skip-eqy requires --flow asic")
    if args.pdk and args.flow != "asic":
        parser.error("--pdk requires --flow asic")
    if args.flow == "asic":
        if args.itf == "all" or (args.profile == "fsm" and args.itf != "reg_iface"):
            parser.error("ASIC requires one --itf (reg_iface for FSM)")
        if any((args.languages, args.lint, args.cdc, args.rdc, args.formal, args.dv, args.dv_setup,
                args.coverage, args.no_coverage, args.library, args.publish)):
            parser.error("ASIC uses the selected Python model and one workload; structural/qualification flows are independent")
        args.test = args.test or "smoke"
    if args.flow in ("l2", "publish") and args.run is None:
        parser.error("--flow l2/publish requires an explicit existing --run")
    if args.flow in ("publish", "check") and args.library is None:
        parser.error("--flow publish/check requires an explicit --library")
    if args.flow in ("publish", "check") and any((args.languages, args.period_ns is not None,
            args.lint, args.cdc, args.rdc, args.formal, args.dv, args.dv_setup, args.coverage, args.no_coverage)):
        parser.error("publication/check uses recorded inputs; producer selection options are not applicable")
    if args.flow == "l2" and (args.languages or args.period_ns is not None):
        parser.error("L2 continuation uses the authored L1 configuration and model languages")
    if (args.flow == "l2" or args.publish) and (args.dv_setup or args.no_coverage):
        parser.error("L2 continuation/publication requires real simulation and coverage")
    if (args.lint or args.cdc or args.rdc or args.formal) and args.flow == "l1":
        parser.error("--lint/--cdc/--rdc/--formal requires an RTL flow")
    if (args.dv or args.dv_setup) and args.flow not in ("both", "full", "l2"):
        parser.error("--dv/--dv-setup requires --flow both or full for a fresh workspace with Model inputs")
    full = args.flow in ("full", "l2")
    args.formal = args.formal or args.flow == "l2" or args.publish
    args.cdc = full or args.cdc
    args.rdc = full or args.rdc
    args.lint = full or args.lint or args.cdc or args.rdc
    args.dv = args.dv or (full and not args.dv_setup)
    args.coverage = args.coverage or (full and args.dv and not args.no_coverage)
    if args.coverage and not args.dv:
        parser.error("--coverage requires --dv")
    if args.flow in ("l1", "rtl", "both", "full", "asic") and args.period_ns is None:
        args.period_ns = 20.0 if args.flow == "asic" else 10.0
    if args.period_ns is not None and not 0 < args.period_ns < float("inf"):
        parser.error("--period-ns must be finite and positive")
    if args.run is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        args.run = FIXTURES.parents[1] / "workspace/runs" / f"{args.profile}-{args.flow}-{stamp}"
    args.run = args.run.expanduser().resolve()
    run = args.run
    if args.flow in ("l2", "publish"):
        if not (run / ".fx/settings.json").is_file():
            parser.error(f"existing configured workspace required: {run}")
    elif run.exists() and args.flow != "asic":
        parser.error(f"run already exists; refusing to overwrite: {run}")
    languages = ()
    if args.flow in ("l1", "both", "full"):
        try:
            languages = fixture_languages(args.profile, tuple(args.languages) if args.languages else None)
        except ValueError as exc:
            parser.error(str(exc))
        if (args.dv or args.dv_setup) and "python" not in languages:
            parser.error("DV requires an authored Python model and tests in the selection")
    args.languages = languages
    config = fixture_settings(args.profile)
    args.name, args.version = config["name"], config["version"]
    args.library = (args.library.expanduser().resolve() if args.library else
                    run.parent / f"{run.name}_library")
    if args.flow in ("l1", "both", "full"):
        release = args.library / args.name / args.version
        restored = run.with_name(f"{run.name}_l1_reloaded")
        if release.exists() or restored.exists():
            parser.error(f"release or restored run already exists: {release}, {restored}")
    if args.release_library is not None:
        args.release_library = args.release_library.expanduser().resolve()
        if args.release_library == args.library:
            parser.error("L1 checkpoint and L2 release libraries must differ")
    return args


def main(argv: list[str] | None = None) -> int:
    """Run the selected fixture through explicit public CLI stages."""
    args = parse_args(argv)
    run = args.run
    interfaces = INTERFACES if args.itf == "all" else (args.itf,)
    if args.languages:
        print("Model languages: " + ", ".join(args.languages), flush=True)
    print(f"Workflow: {args.profile} / {args.flow}", flush=True)
    print(f"Workspace: {run}", flush=True)
    if args.flow not in ("l1", "publish", "check"):
        print(f"Interfaces: {', '.join(interfaces)}", flush=True)
        if args.period_ns is not None:
            print(f"Example fallback/TB period: {args.period_ns:g} ns (authored clock periods preserved)", flush=True)
        print(f"Lint: {args.lint}; CDC: {args.cdc}; RDC: {args.rdc}; "
              f"DV setup: {args.dv or args.dv_setup}; simulations: {args.dv}; coverage: {args.coverage}", flush=True)
    runner = IPFlowRunner()
    runner.jobs = args.jobs
    physical = {key: getattr(args, key) for key in ("core_utilization", "place_density",
                "routing_layer_adjustment", "routing_iterations") if getattr(args, key) is not None}
    started = time.monotonic()
    success = False
    try:
        if args.flow == "asic":
            runner.run_asic(run, args.profile, args.itf, args.test, args.period_ns,
                            args.pdk or "nangate45", skip_eqy=args.skip_eqy,
                            physical=physical, syn_profile=args.syn_profile, syn_strategy=args.syn_strategy,
                            stop_after=args.stop_after or "post_impl")
        if args.flow in ("l1", "rtl", "both", "full"):
            runner.configure(run, args.profile, args.period_ns)
        if args.flow in ("l1", "both", "full"):
            runner.run_l1(run, args.profile, args.languages, interface=args.itf)
            restored = runner.save_and_reload(run, args.library, args.name, args.version, interface=args.itf)
            print(f"L1 restored workspace: {restored}", flush=True)
            if args.flow == "full":
                # Continue from the actual checkpoint, never from the original L1 run.
                run = restored
        if args.flow == "l2":
            runner.require_identity(run, args.profile)
            runner.require_qualification(run, "L1", args.itf)
        if args.flow in ("rtl", "both", "full", "l2"):
            runner.run_rtl(run, args.profile, args.lint, cdc=args.cdc, rdc=args.rdc, interfaces=interfaces)
            if args.dv or args.dv_setup:
                runner.run_dv(run, args.profile, simulate=args.dv, coverage=args.coverage, interfaces=interfaces)
            if args.formal:
                runner.run_formal(run, args.profile, args.itf)
        if args.flow == "publish" or args.publish:
            restored = runner.publish_l2(run, args.profile, args.release_library or args.library,
                                         args.itf, reason=args.review_reason, force=args.force)
            print(f"L2 restored workspace: {restored}", flush=True)
            if args.publish:
                run = restored
                runner.check_restored(run, args.profile, args.itf, args.test)
        elif args.flow == "check":
            runner.load_qualified(args.library / args.name / args.version, run, "L2", args.itf)
            runner.check_restored(run, args.profile, args.itf, args.test)
        runner.execute(run, "evidence", "--summary")
        success = True
    except (subprocess.CalledProcessError, OSError, ValueError) as exc:
        print(f"Workflow stopped: {exc}", file=sys.stderr)
        return 1
    finally:
        try:
            runner.workflow_summary(run, args.profile, args.flow, started, success)
        except (OSError, ValueError) as exc:
            print(f"Could not save workflow measurements: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
