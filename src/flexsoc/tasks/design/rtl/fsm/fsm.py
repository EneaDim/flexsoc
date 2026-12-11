"""Explicit FSM specification acceptance and generation lifecycle."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.evidence.store import EvidenceStore, EvidenceEntry
from flexsoc.tasks.design.rtl.fsm.generator import Interface
from flexsoc.templates.engine import templates


@dataclass(frozen=True, slots=True)
class FSMRequest:
    """Select one FSM and an explicit operation within a workspace."""

    action: str
    name: str
    run_dir: Path | None = None
    publish_rtl: bool = False
    publish_dv: bool = False


@dataclass(frozen=True, slots=True)
class FSMResult:
    """Report actual artifacts and independent input/generation Evidence."""

    action: str
    name: str
    status: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    authored: EvidenceEntry
    generation: EvidenceEntry
    details: dict

    def as_dict(self) -> dict:
        """Serialize the Result and shared Evidence entries for API consumers."""
        result = asdict(self)
        for field in ("authored", "generation"):
            result[field]["record"] = str(result[field]["record"])
        return result


class FSMTask(InternalTask[FSMResult]):
    """Own FSM TXT/CSV, generated collateral and its local Evidence."""

    def __init__(self, request: FSMRequest):
        """Resolve the requested domain without generating or accepting files."""
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", request.name):
            raise ValueError("FSM name must be a simple SystemVerilog identifier")
        self.request = request
        self.run_dir = Workspace(request.run_dir).root
        self.store = EvidenceStore(self.run_dir)
        self.stage = f"design/rtl/fsm/{request.name}"
        self.generation_stage = f"{self.stage}/generation"
        self.folder = self.run_dir / self.stage
        self.sources = {f"{self.stage}/{request.name}.{ext}":
                        self.store.checked_file(f"{self.stage}/{request.name}.{ext}")
                        for ext in ("txt", "csv")}

    def setup(self) -> FSMResult:
        """Create missing authored inputs, preserving every existing edit."""
        created = False
        for path, template in zip(self.sources.values(), ("transitions.txt.j2", "states.csv.j2")):
            if path.exists() and not path.is_file():
                raise ValueError(f"Not a regular FSM source: {path}")
            if not path.exists():
                templates.write(f"design/rtl/fsm/{template}", path)
                created = True
        return self.inspect("CREATED" if created else "PRESERVED")

    def validate(self) -> FSMResult:
        """Check the specification before explicitly accepting its exact bytes."""
        snapshot = self.store.fingerprint(self.sources)
        model = Interface(self.request.name, inputs_dir=self.folder, outputs_dir=self.folder)
        model.read_inputs(self.request.name)
        if self.store.fingerprint(self.sources) != snapshot:
            raise ValueError("FSM inputs changed during validation")
        self.store.publish("accept", self.stage, self.sources)
        return self.inspect("ACCEPTED")

    def run(self) -> FSMResult:
        """Dispatch one requested operation without invoking another stage."""
        action = self.request.action
        if self.request.publish_rtl and action != "run":
            raise ValueError("--publish-rtl requires --run")
        if self.request.publish_dv and action != "run":
            raise ValueError("--publish-dv requires --run")
        if action == "setup":
            return self.setup()
        if action == "validate":
            return self.validate()
        if action == "run":
            return self.generate()
        if action in {"summary", "show"}:
            return self.inspect()
        raise ValueError(f"Unsupported FSM action: {action}")

    def inspect(self, status: str | None = None) -> FSMResult:
        """Read recorded status and details without running the generator."""
        authored = self.store.inspect_one(self.stage)
        generation = self.store.inspect_one(self.generation_stage)
        details = {}
        report = f"{self.stage}/{self.request.name}_patterns.json"
        if (generation.integrity == "VERIFIED" and report in generation.outputs
                and report not in generation.changes):
            patterns = json.loads(self.store.checked_file(report).read_text(encoding="utf-8"))
            details = {"steps": len(patterns), "transitions": len({
                (p["from"], p["to"], p["condition"]) for p in patterns})}
            if self.request.action == "show":
                details["patterns"] = patterns
        return FSMResult(self.request.action, self.request.name,
                         status or ("GENERATED" if generation.state == "RECORDED" else "NOT_RUN"),
                         tuple(str(p) for p in self.sources.values() if p.is_file()),
                         tuple(str(self.run_dir / p) for p in generation.outputs
                               if self.store.checked_file(p).is_file()),
                         authored, generation, details)

    def generate(self) -> FSMResult:
        """Produce RTL, DOT and DV patterns from the accepted specification only."""
        accepted = self.store.inspect_one(self.stage)
        snapshot = self.store.fingerprint(self.sources)
        if (accepted.state, accepted.freshness, accepted.integrity) != (
                "ACCEPTED", "CLEAN", "VERIFIED") or accepted.inputs != snapshot:
            raise ValueError("FSM specification is not accepted and current; run fx fsm --validate")
        name = self.request.name
        outputs = {f"{self.stage}/{name}.sv", f"{self.stage}/{name}_pkg.sv",
                   f"{self.stage}/{name}.gv", f"{self.stage}/{name}_patterns.json"}
        if self.request.publish_rtl:
            outputs.update({f"design/rtl/core/{name}.sv", f"design/rtl/core/{name}_pkg.sv"})
        previous = self.store.inspect_one(self.generation_stage)
        if previous.integrity == "CORRUPT":
            raise ValueError("FSM generation Evidence is corrupt; refusing to replace outputs")
        scenario_name = f"fsm_{name}_transitions"
        scenario_root = "dv/rtl/functional/scenarios"
        package = f"{scenario_root}/__init__.py"
        if self.request.publish_dv:
            outputs.update({f"{scenario_root}/{scenario_name}.py",
                            f"{scenario_root}/{name}_patterns.json"})
            # The root package may already be authored or owned by another producer.
            if package in previous.outputs or not self.store.checked_file(package).exists():
                outputs.add(package)
            elif not self.store.checked_file(package).is_file():
                raise ValueError("RTL scenarios package is not a regular file")
        if previous.outputs and not previous.outputs.keys() <= outputs:
            missing = previous.outputs.keys() - outputs
            flag = ("--publish-rtl" if any(p.startswith("design/rtl/core/") for p in missing)
                    else "--publish-dv")
            raise ValueError(f"FSM destination differs from the previous generation; "
                             f"repeat {flag} to keep published outputs current")
        destinations = {relative: self.store.checked_file(relative) for relative in sorted(outputs)}
        # Never replace authored or manually edited generated artifacts.
        for relative, path in destinations.items():
            if path.exists() and (relative not in previous.outputs or
                                  self.store.sha256(path) != previous.outputs[relative]):
                raise FileExistsError(f"Refusing to overwrite unowned or edited FSM output: {path}")
        # Complete every producer in a temporary directory before publishing any output.
        with TemporaryDirectory(prefix="flexsoc-fsm-") as temporary:
            temp = Path(temporary)
            model = Interface(name, inputs_dir=self.folder, outputs_dir=temp)
            model.read_inputs(name)
            model.write_sv()
            model.write_gv()
            model.states_walkthrough()
            model.write_patterns()
            if self.request.publish_dv:
                self.render_scenario(model, temp, scenario_name)
                if package in outputs:
                    (temp / "__init__.py").write_text(
                        '"""RTL verification scenarios."""\n', encoding="utf-8")
            if self.store.fingerprint(self.sources) != snapshot:
                raise ValueError("FSM inputs changed during generation")
            for path in destinations.values():
                path.parent.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(dir=path.parent, prefix=".fsm-", delete=False) as stream:
                    staged = Path(stream.name)
                    stream.write((temp / path.name).read_bytes())
                try:
                    os.replace(staged, path)
                finally:
                    staged.unlink(missing_ok=True)
        self.store.publish("record", self.generation_stage, self.sources, destinations)
        return self.inspect("GENERATED")

    def render_scenario(self, model: Interface, temp: Path, scenario_name: str) -> None:
        """Adapt the closed transition walk to native cycle checks and feasible holds."""
        holds = {}
        for state in model.states:
            outgoing = model.transitions_from[state]
            expression = " | ".join(f"({edge.cond})" for edge in outgoing)
            try:
                signals, values = model.truth_table(expression, False)
            except ValueError:
                # A complete guard partition has no implicit hold cycle.
                continue
            chosen = dict(zip(signals, map(int, values)))
            holds[state] = {signal: chosen.get(signal, 0) for signal in model.signals}
        reset = model.states[0]
        if reset not in holds:
            raise ValueError("Direct DV scenario requires an input vector that holds the reset state "
                             "after reset release; generate RTL/patterns without --publish-dv "
                             "and author an explicit integration scenario")
        expected = {"state_o": 0, **{key: int(value) for key, value in
                                    model.outputs_by_state[reset].items()}}
        templates.write("design/rtl/fsm/scenario.py.j2", temp / f"{scenario_name}.py",
                        scenario_name=scenario_name, pattern_file=f"{self.request.name}_patterns.json",
                        reset=repr(reset), expected=repr(expected), holds=repr(holds))
