"""Evaluate one mapped or routed netlist/workload using recorded ASIC Evidence."""
from pathlib import Path

from flexsoc.tasks.core.asic import ASICReader, StageRequest
from flexsoc.tasks.core.pdk.views import accepted_technology
from flexsoc.tasks.impl.impl import physical_phases


class AsicPolicy:
    """Share L3/L4 checks; add physical gates only for the routed boundary."""

    def __init__(self, qualification):
        """Bind the selected attestation; do not invoke any producer."""
        self.qualification = qualification

    def evaluate(self):
        """Collect mandatory gates, limitations and the exact verified inventory."""
        q = self.qualification
        run = q.run_dir
        bus = q.request.interface
        test = q.request.test
        physical = q.request.level == "L4"
        abstraction = "post_impl" if physical else "post_syn"
        impl = f"impl/{bus}"
        checks, issues, files, external = {}, [], {}, {}

        def gate(label, operation):
            # Keep independent diagnostics visible even when an earlier gate fails.
            try:
                checks[label] = operation() or "PASS"
            except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
                checks[label] = "FAIL"
                issues.append(f"{label}: {exc}")

        def merge(target, inventory):
            for name, digest in inventory.items():
                if name in target and target[name] != digest:
                    raise ValueError(f"conflicting qualification fingerprints: {name}")
                target[name] = digest

        try:
            reader = ASICReader(StageRequest(action="show", run_dir=run, interface=bus),
                                f"signoff/{abstraction}")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {"Synthesis inputs": "FAIL"}, [str(exc)], {}, {}
        store = reader.store

        def track(stage, state):
            """Consume the existing ASIC inventory, including Evidence records/seals."""
            entry = store.inspect_one(stage)
            if (entry.state, entry.freshness, entry.integrity) != (state, "CLEAN", "VERIFIED"):
                raise ValueError(f"{stage}: expected {state}/CLEAN/VERIFIED")
            merge(files, entry.inputs)
            merge(files, entry.outputs)
            for path in (entry.record, entry.record.with_suffix(".sha256")):
                merge(files, {path.relative_to(run).as_posix(): store.sha256(path)})
            return entry

        prerequisite_files = set()

        def prerequisites():
            # The PPA snapshot has the same technical inputs as independent SYN;
            # a local L1/L2 release or Graph execution is not a prerequisite.
            _, _, inputs, _ = reader.rtl_inputs()
            merge(files, store.fingerprint(inputs))
            track("pdk", "ACCEPTED")
            accepted_technology(store)
            track(f"syn/{bus}", "ACCEPTED")
            prerequisite_files.update(files)

        gate("Synthesis inputs", prerequisites)

        def require_dependency(entry, dependency, state="RECORDED"):
            """Require the current upstream decision and its exact sealed inventory."""
            source = track(dependency, state)
            required = {source.record.relative_to(run).as_posix(),
                        source.record.with_suffix(".sha256").relative_to(run).as_posix(),
                        *source.inputs, *source.outputs}
            if not required <= entry.inputs.keys():
                raise ValueError(f"result does not bind {dependency}")

        def recorded(stage, expected):
            """Read an existing result with the same freshness checks as fx signoff."""
            result = reader.inspect_stage(stage)
            if (result.status, result.freshness, result.integrity) != (expected, "CLEAN", "VERIFIED"):
                raise ValueError(f"expected {expected}/CLEAN/VERIFIED; got "
                                 f"{result.status}/{result.freshness}/{result.integrity}")
            entry = track(f"{stage}/execution", "RECORDED")
            require_dependency(entry, stage, "ACCEPTED")
            # Every ASIC analysis must bind the accepted technology and the exact
            # synthesis execution record; an unrelated successful result is not enough.
            if not {"pdk/settings.json", "pdk/views.json", (store.workspace.metadata / "settings.json").relative_to(run).as_posix()} <= entry.inputs.keys():
                raise ValueError("required ASIC inputs are not sealed")
            if stage != f"syn/{bus}":
                require_dependency(entry, f"syn/{bus}/execution")
                if physical and stage.startswith("signoff/post_impl/"):
                    require_dependency(entry, f"{impl}/execution")
            elif not prerequisite_files <= entry.inputs.keys():
                raise ValueError("synthesis does not bind the current accepted input closure")
            merge(external, result.details["external"])
            return result.details, entry

        def synthesis():
            data, entry = recorded(f"syn/{bus}", "GENERATED")
            netlist = data["artifacts"]["netlist"]
            if netlist not in entry.outputs or store.checked_file(netlist).stat().st_size == 0:
                raise ValueError("mapped netlist is not a sealed nonempty output")

        gate("SYN", synthesis)

        def implementation():
            """Require routed artifacts, all native checkpoints and measured zero violations."""
            data, entry = recorded(impl, "GENERATED")
            artifacts = data["artifacts"]
            for kind in ("netlist", "sdc", "spef", "odb", "gds"):
                path = artifacts[kind]
                if path not in entry.outputs or store.checked_file(path).stat().st_size == 0:
                    raise ValueError(f"missing sealed nonempty implementation {kind}")
            phases = data["phases"]
            expected = physical_phases(accepted_technology(store).platform, reader.top)
            if [phase["target"] for phase in phases] != [phase["target"] for phase in expected]:
                raise ValueError("incomplete physical checkpoint sequence")
            attempt = Path(data["attempt"])
            if attempt.parent.as_posix() != f"{impl}/attempts" or not attempt.name.isascii() or not attempt.name.isdigit():
                raise ValueError("invalid physical attempt")
            for phase, specification in zip(phases, expected):
                if phase["status"] not in ("COMPLETED", "REUSED") or phase["checkpoints"] != specification["checkpoints"]:
                    raise ValueError("incomplete physical checkpoint")
                for name in phase["checkpoints"]:
                    path = (attempt / name).as_posix()
                    if path not in entry.outputs or store.checked_file(path).stat().st_size == 0:
                        raise ValueError(f"missing sealed physical checkpoint: {path}")
            # The canonical simulation netlist is copied from final.v by IMPL.
            # Other artifact references must identify this exact routed attempt.
            final = {Path(name).suffix: (attempt / name).as_posix() for name in expected[-1]["checkpoints"]}
            for kind in ("sdc", "spef", "odb", "gds"):
                if artifacts[kind] != final[f".{kind}"]:
                    raise ValueError(f"foreign implementation artifact: {kind}")
            if (artifacts["netlist"] != (attempt / f"{reader.top}.v").as_posix()
                    or entry.outputs[artifacts["netlist"]] != entry.outputs[final[".v"]]):
                raise ValueError("canonical netlist does not match final routed netlist")
            qor = data["qor_metrics"]
            drc = qor["metrics"]["route_drc_errors"]
            overflow = qor["routing"]["total"]["overflow"]
            if any(type(value) not in (int, float) or value != 0 for value in (drc, overflow)):
                raise ValueError("native routing DRC and overflow must both be measured zero")
            warnings = [item["code"] for item in qor["routing"].get("diagnostics", [])
                        if item["severity"] == "WARNING"]
            detail = "all physical checkpoints; routing DRC=0; overflow=0"
            if warnings:
                detail += "; native warnings: " + ", ".join(sorted(set(warnings)))
            return f"PASS ({detail}; foundry checks not qualified)"

        if physical:
            gate("IMPL", implementation)
        base = f"signoff/{abstraction}/{bus}"

        def sta():
            data, _ = recorded(f"{base}/sta", "PASS")
            corners = data["corners"]
            if not corners or set(corners) != set(accepted_technology(store).timing_corners):
                raise ValueError("missing declared STA corners")
            for corner in corners.values():
                if corner["modes"]["setup"]["status"] != "PASS" or not corner["constraint_ok"]:
                    raise ValueError("setup or core constraint gate did not pass")
                allowed_hold = ("PASS",) if physical else ("PASS", "ADVISORY")
                if corner["modes"]["hold"]["status"] not in allowed_hold:
                    raise ValueError("hold assessment is missing or invalid")
            return ("PASS (post-route setup and hold pass across declared corners)" if physical else
                    "PASS (pre-CTS hold is advisory; routed timing not established)")

        gate("STA", sta)
        def estimate():
            data, _ = recorded(f"{base}/power_estimate", "GENERATED")
            if data["stage"] != abstraction or data["activity_source"] != "primary_input_assumption":
                raise ValueError(f"vectorless {abstraction} estimate required")
            return "PASS (vectorless estimate)"

        gate("Power Estimate", estimate)

        def gls():
            data, entry = recorded(f"{base}/gls/{test}", "PASS")
            for dependency in ("dv/rtl/functional", f"dv/rtl/functional/scenario/{test}",
                               f"dv/rtl/tb/{bus}/cocotb"):
                require_dependency(entry, dependency, "ACCEPTED")
            if (data["test"] != test or data["checks"] <= 0 or data["failed_checks"] != 0
                    or data["inputs_applied"] <= 0 or data["junit_cases"] <= 0):
                raise ValueError("selected workload has no verified passing functional checks")
            return f"PASS ({test}; {data['checks']} checks; zero-delay simulation)"

        gate("GLS", gls)

        def power():
            data, entry = recorded(f"{base}/power_analysis/{test}", "GENERATED")
            require_dependency(entry, f"{base}/gls/{test}/execution")
            if data["workload"] != test or data["activity_source"] != "gate_vcd":
                raise ValueError("selected gate-level workload is not recorded")
            return (f"PASS (generated estimate; annotation {data['annotated_percent']}%; "
                    f"instance model {data['instance_power_model_review']}; power accuracy not qualified)")

        gate("Power Analysis", power)

        def fusion():
            data, entry = recorded(f"{base}/fusion/{test}", "GENERATED")
            require_dependency(entry, f"{base}/power_analysis/{test}/execution")
            require_dependency(entry, f"{base}/sta/execution")
            if data["workload"] != test:
                raise ValueError("selected correlated workload is not recorded")
            return "PASS (recorded correlation, not marginal path energy)"

        gate("Fusion", fusion)

        def eqy():
            stage = f"{base}/eqy"
            entry = store.inspect_one(f"{stage}/execution")
            # Optional means absent, not a waiver of an existing failure or
            # corrupt/stale proof. Any later EQY execution changes the decision.
            if entry.integrity == "MISSING":
                if entry.record.exists() or entry.record.with_suffix(".sha256").exists():
                    raise ValueError("incomplete EQY evidence")
                return "NOT_RUN (optional; formal equivalence not established)"
            data, _ = recorded(stage, "PASS")
            if not data["partitions"] or data["proven_partitions"] != data["partitions"]:
                raise ValueError("incomplete equivalence proof")
            return "PASS (recorded equivalence proof)"

        gate("EQY", eqy)
        scope = "no L1/L2/L3 or L5 physical signoff claim" if physical else "no L1/L2 or physical signoff claim"
        checks["Qualification scope"] = f"LIMITED ({bus}/{test}; {scope})"
        if not issues:
            for path in (Path(__file__), Path(__file__).with_name("qualify.py")):
                merge(external, {str(path.resolve()): store.sha256(path.resolve())})
        return checks, issues, files, external
