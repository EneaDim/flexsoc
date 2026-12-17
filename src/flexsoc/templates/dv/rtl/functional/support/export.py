"""Portable Model vectors and simulation export, independent of framework Evidence."""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict
from pathlib import Path
from typing import NamedTuple


# Model Test vector format, validation and exact numerical encoding.

def _identifier(value: object) -> bool:
    """Check a portable vector identifier."""
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value) is not None


def _identity(case: str, seed: int) -> str:
    """Use a stable case and seed as the filename, never an authored path."""
    if not _identifier(case) or type(seed) is not int or seed < 0:
        raise ValueError("invalid vector case or seed")
    return f"{case}-{seed}.json"


def _scalar(value: object) -> bool:
    """Recognize supported scalar configuration values."""
    return type(value) in (int, bool, str)


def validate_numeric_format(fmt: dict) -> None:
    """Validate an explicit fixed-point output comparison in reference units."""
    if (not isinstance(fmt, dict) or set(fmt) != {"width", "signed", "fractional_bits", "atol", "rtol"}
            or type(fmt["width"]) is not int or not 1 <= fmt["width"] <= 4096
            or type(fmt["signed"]) is not bool
            or type(fmt["fractional_bits"]) is not int
            or not 0 <= fmt["fractional_bits"] <= fmt["width"]
            or any(not finite_number(fmt[key]) or fmt[key] < 0 for key in ("atol", "rtol"))):
        raise ValueError("invalid numerical output comparison format")


def finite_number(value: object) -> bool:
    """Accept real JSON numbers, rejecting booleans and non-finite floats."""
    return type(value) is int or (type(value) is float and math.isfinite(value))


def validate_vectors(data: dict) -> None:
    """Validate exact inputs and exact or numerical expected outputs without coercion."""
    if (not isinstance(data, dict)
            or set(data) != {"schema", "case", "seed", "configuration", "inputs", "expected"}
            or type(data["schema"]) is not int or data["schema"] not in (1, 2)):
        raise ValueError("invalid portable vector schema")
    _identity(data["case"], data["seed"])
    config = data["configuration"]
    if not isinstance(config, dict) or any(
            not _identifier(key) or not (_scalar(value) or
                isinstance(value, list) and all(_scalar(item) for item in value))
            for key, value in config.items()):
        raise ValueError("invalid vector configuration")
    for direction in ("inputs", "expected"):
        streams = data[direction]
        if not isinstance(streams, dict) or not streams:
            raise ValueError(f"missing vector {direction}")
        for name, stream in streams.items():
            if (not _identifier(name) or not isinstance(stream, dict)
                    or set(stream) != {"fields", "records"}):
                raise ValueError(f"invalid vector stream: {name}")
            fields, records = stream["fields"], stream["records"]
            if not isinstance(fields, dict) or not fields:
                raise ValueError(f"missing vector fields: {name}")
            for field, fmt in fields.items():
                if not _identifier(field) or not isinstance(fmt, dict):
                    raise ValueError(f"invalid vector field format: {name}.{field}")
                if (data["schema"] == 2 and direction == "expected"
                        and set(fmt) == {"width", "signed", "fractional_bits", "atol", "rtol"}):
                    validate_numeric_format(fmt)
                elif (set(fmt) != {"width", "signed"}
                      or type(fmt["width"]) is not int or not 1 <= fmt["width"] <= 4096
                      or type(fmt["signed"]) is not bool):
                    raise ValueError(f"invalid vector field format: {name}.{field}")
            if not isinstance(records, list) or not records:
                raise ValueError(f"missing vector records: {name}")
            for record in records:
                if not isinstance(record, dict) or set(record) != set(fields):
                    raise ValueError(f"vector record fields disagree: {name}")
                for field, value in record.items():
                    fmt = fields[field]
                    if "fractional_bits" in fmt:
                        if not finite_number(value):
                            raise ValueError(f"invalid numerical reference: {name}.{field}")
                        continue
                    bits = fmt["width"] - int(fmt["signed"])
                    low = -(1 << bits) if fmt["signed"] else 0
                    if type(value) is not int or not low <= value < (1 << bits):
                        raise ValueError(f"vector value out of range: {name}.{field}")


def write_vectors(artifact_dir: Path, data: dict) -> Path:
    """Export checked values under the native Model Test artifact directory.

    This is not a PASS decision: only the native runner and Evidence can
    establish that the authored case actually passed.
    """
    validate_vectors(data)
    path = artifact_dir / "vectors" / _identity(data["case"], data["seed"])
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError(f"unsafe vector artifact path: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Reject duplicate exports rather than silently replacing another test's data.
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    return path


class VerifiedVectors(NamedTuple):
    """Validated vector data and consumed files; not itself an Evidence seal."""

    data: dict
    dependencies: tuple[Path, ...]


def read_vectors(run_dir: Path, case: str, seed: int, *, runner: str = "python") -> VerifiedVectors:
    """Read portable data locally; only the backend can verify Model Evidence."""
    filename = _identity(case, seed)
    if runner not in {"python", "c", "octave", "matlab"}:
        raise ValueError("invalid vector runner")
    path = Path(run_dir) / "dv" / "model" / "results" / runner / "vectors" / filename
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
        raise ValueError(f"missing or unsafe Model vector: {runner}/{filename}")
    data = json.loads(path.read_text(encoding="utf-8"))
    validate_vectors(data)
    if (data["case"], data["seed"]) != (case, seed):
        raise ValueError("vector identity disagrees with requested case and seed")
    return VerifiedVectors(data, (path.absolute(),))


def wire_records(stream: dict) -> tuple[dict[str, int], ...]:
    """Convert validated signed numerical codes to unsigned HDL bit patterns."""
    if any("fractional_bits" in fmt for fmt in stream["fields"].values()):
        raise ValueError("numerical expectations are not raw wire records")
    return tuple({field: value & ((1 << stream["fields"][field]["width"]) - 1)
                  for field, value in record.items()} for record in stream["records"])


# RTL run export: configuration, transfers and control events.

class RunArtifacts:
    """Export actual simulation data, without creating another Evidence manifest."""

    def __init__(self, root: Path | None, tb):
        """Resolve scalar widths from simulator handles, not guessed constants."""
        self.root = root
        self.widths = {}
        self.index = 0
        for name, monitor in tb.monitors.items():
            self.widths[name] = {}
            for field, pin in monitor.binding.fields.items():
                handle = getattr(tb.dut, pin)
                self.widths[name][field] = len(handle) if hasattr(handle, "__len__") else 1
        if root is not None:
            root.mkdir(parents=True, exist_ok=True)
            scenario = tb.scenario
            (root / "config.json").write_text(json.dumps({
                "scenario": scenario.name, "seed": scenario.seed,
                "rtl_parameters": scenario.rtl_parameters, "model_config": scenario.model_config,
                "clocks_ps": tb.clocks,
                "resets": tb.resets, "csr_config": [asdict(op) for op in scenario.csr_config],
                "requirements": scenario.requirements, "timeout_us": scenario.timeout_us,
                "drain_cycles": scenario.drain_cycles, "ignored_outputs": scenario.ignored_outputs,
                "vectors": {name: {"fields": fields, "encoding": "raw unsigned bit patterns",
                                     "format": "hex" if len(fields) == 1 else "jsonl"}
                            for name, fields in self.widths.items()},
            }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            for name, records in scenario.inputs.items():
                for record in records:
                    self.record("inputs", name, record)

    def record(self, category: str, name: str, record: dict[str, int]):
        """Write scalar records as fixed-width hex, structured records as JSONL."""
        if self.root is None:
            return
        widths = self.widths[name]
        if len(widths) == 1:
            field, width = next(iter(widths.items()))
            line, suffix = format(record[field], f"0{(width + 3) // 4}x"), "vec"
        else:
            line, suffix = json.dumps(record, sort_keys=True), "jsonl"
        path = self.root / category / f"{name}.{suffix}"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")

    def expectation(self, name: str, frame, start: int):
        """Export exact bits or explicit numerical references with transaction ordinals."""
        if self.root is None:
            return
        if not frame.numeric:
            for record in frame.records:
                self.record("expected", name, record)
            return
        path = self.root / "expected" / f"{name}.numeric.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            for index, record in enumerate(frame.records, start=start):
                stream.write(json.dumps({"ordinal": index, "reference": record,
                                         "numeric": frame.numeric}, sort_keys=True, allow_nan=False) + "\n")

    def event(self, operation: str, **fields):
        """Append the observed simulation time and operation to an incremental trace."""
        if self.root is None:
            return
        from cocotb.utils import get_sim_time
        with (self.root / "control.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"seq": self.index, "time_ps": int(get_sim_time(unit="ps")),
                                     "op": operation, **fields}, sort_keys=True) + "\n")
        self.index += 1
