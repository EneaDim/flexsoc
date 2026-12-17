"""Authored scenario contracts and isolated Python discovery."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable, Literal, TYPE_CHECKING

from .export import (VerifiedVectors, finite_number, validate_numeric_format,
                     validate_vectors, wire_records)

if TYPE_CHECKING:
    from .runtime import Testbench


_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_REGISTER = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*\Z")


def _identifier(value: str, label: str, *, register: bool = False) -> str:
    """Validate an authored identifier or dotted register path."""
    if not isinstance(value, str) or not (_REGISTER if register else _IDENTIFIER).fullmatch(value):
        raise ValueError(f"invalid {label}: {value!r}")
    return value


def _value(value: int, label: str) -> int:
    """Validate an unsigned integer operand."""
    if isinstance(value, bool):
        return int(value)
    if not isinstance(value, int) or value < 0:
        raise ValueError(f"{label} must be a nonnegative integer")
    return value


@dataclass(frozen=True, slots=True)
class Register:
    """One ordered CONFIG access, using the original generated register path."""

    kind: Literal["write", "expect", "poll"]
    name: str
    value: int
    mask: int | None = None
    timeout_cycles: int = 100

    def __post_init__(self) -> None:
        """Validate the static register request without accessing hardware."""
        if self.kind not in {"write", "expect", "poll"}:
            raise ValueError(f"invalid CSR operation: {self.kind}")
        _identifier(self.name, "CSR register", register=True)
        _value(self.value, "CSR value")
        if self.mask is not None:
            _value(self.mask, "CSR mask")
        if not isinstance(self.timeout_cycles, int) or self.timeout_cycles <= 0:
            raise ValueError("CSR poll requires a positive timeout")


@dataclass(frozen=True, slots=True)
class StreamExpectation:
    """Ordered expected transfers, with an optional frame gap/continuity contract."""

    records: tuple[dict[str, int | float], ...]
    min_idle_cycles: int = 0
    contiguous: bool = False
    numeric: dict[str, dict] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Reject empty frames and invalid gap settings."""
        if not self.records or self.min_idle_cycles < 0:
            raise ValueError("stream expectation needs records and a nonnegative idle gap")
        if not isinstance(self.numeric, dict):
            raise ValueError("numeric comparison formats must be a mapping")
        for name, fmt in self.numeric.items():
            _identifier(name, "numerical field")
            validate_numeric_format(fmt)
        for record in self.records:
            if not record or not set(self.numeric) <= set(record):
                raise ValueError("empty stream payload or missing numerical field")
            for name, value in record.items():
                _identifier(name, "payload field")
                if name in self.numeric:
                    if not finite_number(value):
                        raise ValueError(f"invalid numerical reference: {name}")
                else:
                    _value(value, "payload value")

    @classmethod
    def from_vector(cls, stream: dict, *, min_idle_cycles=0, contiguous=False) -> StreamExpectation:
        """Bind a validated Model output stream, encoding only its exact fields."""
        numeric = {name: dict(fmt) for name, fmt in stream["fields"].items()
                   if "fractional_bits" in fmt}
        records = tuple({name: value if name in numeric else
                         value & ((1 << stream["fields"][name]["width"]) - 1)
                         for name, value in record.items()} for record in stream["records"])
        return cls(records, min_idle_cycles, contiguous, numeric)


@dataclass(slots=True)
class Scenario:
    """Authored data and native async functional sequence; no simulator handles."""

    name: str
    sequence: Callable[[Testbench], Awaitable[None]]
    rtl_parameters: dict[str, int] = field(default_factory=dict)
    csr_config: tuple[Register, ...] = ()
    inputs: dict[str, tuple[dict[str, int], ...]] = field(default_factory=dict)
    expected: dict[str, tuple[StreamExpectation, ...]] = field(default_factory=dict)
    clock_periods: dict[str, int] = field(default_factory=dict)
    requirements: tuple[str, ...] = ()
    timeout_us: int = 1000
    seed: int = 1
    drain_cycles: int = 4
    ignored_outputs: dict[str, str] = field(default_factory=dict)
    model_config: dict[str, int | bool | str] = field(default_factory=dict)
    model_vector: VerifiedVectors | None = None

    def validate(self, *, clocks: set[str] | None = None, interfaces: dict | None = None) -> None:
        """Validate static authored content; dynamic references are checked at use."""
        import inspect
        _identifier(self.name, "scenario name")
        if not inspect.iscoroutinefunction(self.sequence):
            raise ValueError("scenario sequence must be async def")
        for name, value in self.rtl_parameters.items():
            _identifier(name, "RTL parameter")
            _value(value, "RTL parameter value")
        for name, value in self.model_config.items():
            _identifier(name, "model configuration key")
            if not isinstance(value, (int, bool, str)):
                raise ValueError(f"unsupported model configuration value: {name}")
        for name, period in self.clock_periods.items():
            _identifier(name, "clock")
            if not isinstance(period, int) or period < 4 or period % 2:
                raise ValueError(f"{name}: period must be an even number of ps >= 4")
        if not all(isinstance(item, Register) for item in self.csr_config):
            raise ValueError("CONFIG accepts only ordered Register operations")
        for name, records in self.inputs.items():
            _identifier(name, "input interface")
            for record in records:
                if not record:
                    raise ValueError("empty input record")
                for key, value in record.items():
                    _identifier(key, "input field")
                    _value(value, "input value")
        for name, frames in self.expected.items():
            _identifier(name, "output interface")
            if not all(isinstance(frame, StreamExpectation) for frame in frames):
                raise ValueError("expected streams must contain StreamExpectation records")
        for name, reason in self.ignored_outputs.items():
            _identifier(name, "ignored output")
            if not isinstance(reason, str) or not reason.strip() or name in self.expected:
                raise ValueError("ignored outputs require a reason and cannot have expected data")
        if not isinstance(self.timeout_us, int) or self.timeout_us <= 0:
            raise ValueError("scenario requires a positive timeout_us")
        if not isinstance(self.drain_cycles, int) or self.drain_cycles <= 0:
            raise ValueError("scenario requires a positive drain_cycles")
        _value(self.seed, "seed")
        if self.model_vector is not None:
            self.validate_model_vector()
        if interfaces is not None:
            sources = {name for name, item in interfaces.items() if item["direction"] == "input"}
            outputs = set(interfaces) - sources
            if not set(self.inputs) <= sources or set(self.expected) | set(self.ignored_outputs) != outputs:
                raise ValueError("scenario capabilities disagree with configured verification interfaces")
            for name, records in self.inputs.items():
                if any(set(record) != set(interfaces[name]["fields"]) for record in records):
                    raise ValueError(f"{name}: input payload fields disagree with binding")
            for name, frames in self.expected.items():
                if any(set(record) != set(interfaces[name]["fields"]) for frame in frames for record in frame.records):
                    raise ValueError(f"{name}: expected payload fields disagree with binding")
            if clocks is not None:
                known = clocks | {item["clock"] for item in interfaces.values() if item.get("clock")}
                if set(self.clock_periods) - known:
                    raise ValueError("scenario contains an unconfigured clock override")

    def validate_model_vector(self) -> None:
        """Bind the explicit Model case, transactions and numerical acceptance policies."""
        vector = self.model_vector
        if not isinstance(vector, VerifiedVectors) or not vector.dependencies:
            raise ValueError("model_vector must be loaded through the vector reader")
        data = vector.data
        validate_vectors(data)
        if (self.name, self.seed) != (data["case"], data["seed"]):
            raise ValueError("Scenario identity disagrees with Model vector")
        if self.inputs != {name: wire_records(stream) for name, stream in data["inputs"].items()}:
            raise ValueError("Scenario inputs disagree with Model vector")
        # Authored frames may impose timing constraints; their flattened values
        # must nevertheless be exactly the checked numerical transfer sequence.
        expected = {name: tuple(record for frame in frames for record in frame.records)
                    for name, frames in self.expected.items()}
        reference = {name: StreamExpectation.from_vector(stream) for name, stream in data["expected"].items()}
        if (expected != {name: frame.records for name, frame in reference.items()}
                or any(frame.numeric != reference[name].numeric for name, frames in self.expected.items()
                       for frame in frames)):
            raise ValueError("Scenario expectations or numerical comparisons disagree with Model vector")
        scalar_config = {key: value for key, value in data["configuration"].items()
                         if not isinstance(value, list)}
        if self.model_config != scalar_config:
            raise ValueError("Scenario configuration disagrees with Model vector")

    @property
    def vector_dependencies(self) -> tuple[Path, ...]:
        """Return only explicitly consumed Model Test provenance files."""
        return self.model_vector.dependencies if self.model_vector is not None else ()


def is_scenario_module(path: Path) -> bool:
    """Identify a top-level build factory from syntax, never by importing a module."""
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"unsafe RTL scenario source: {path}")
    if path.name.startswith("_"):
        return False
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return any(isinstance(node, ast.FunctionDef) and node.name == "build" for node in tree.body)


def _scenario_python_files(root: Path) -> tuple[Path, ...]:
    """Discover visible authored Python modules without importing or following symlinks."""
    if any(path.is_symlink() for path in (root, *root.parents)):
        raise ValueError(f"unsafe RTL scenarios package: {root}")
    if not root.exists():
        return ()
    if not root.is_dir():
        raise ValueError(f"RTL scenarios root is not a directory: {root}")
    files = []
    pending = [root]
    while pending:
        directory = pending.pop()
        for path in sorted(directory.iterdir()):
            if path.name.startswith(".") or path.name in {
                    "__pycache__", "results", "build", "dist", "sim_build"}:
                continue
            if path.is_symlink():
                raise ValueError(f"unsafe RTL scenario source: {path}")
            if path.is_dir():
                pending.append(path)
            elif path.suffix == ".py":
                if not path.is_file():
                    raise ValueError(f"unsafe RTL scenario source: {path}")
                files.append(path)
    return tuple(sorted(files))


def scenario_sources(root: Path) -> tuple[Path, ...]:
    """Discover nested authored factories with globally unique stable scenario IDs."""
    sources = {}
    for path in _scenario_python_files(root):
        if path.suffix != ".py" or not is_scenario_module(path):
            continue
        relative = path.relative_to(root)
        if any(not _IDENTIFIER.fullmatch(part) or part.startswith("_")
               for part in (*relative.parts[:-1], path.stem)):
            raise ValueError(f"invalid RTL scenario module path: {relative}")
        for parent in path.parents:
            if not (parent / "__init__.py").is_file():
                raise ValueError(f"RTL scenario package missing __init__.py: {parent}")
            if parent == root:
                break
        if path.stem in sources:
            raise ValueError(f"duplicate RTL scenario ID {path.stem}: {sources[path.stem]} and {path}")
        sources[path.stem] = path
    return tuple(sources[name] for name in sorted(sources))


def load_scenario(folder: str | "Path", name: str, *, seed: int | None = None) -> Scenario:
    """Build one authored Python scenario from its own package.

    The isolated package name permits different workspaces in one CLI process.
    Importing a Python scenario executes authored Python; callers must not use
    this during read-only list, show or summary operations.
    """
    import hashlib
    import importlib.util
    import sys
    from pathlib import Path

    folder = Path(folder)
    if folder.is_symlink():
        raise ValueError(f"unsafe RTL scenarios package: {folder}")
    root = folder.resolve()
    if not _IDENTIFIER.fullmatch(name) or name.startswith("_"):
        raise ValueError(f"invalid RTL scenario name: {name!r}")
    source = next((path for path in scenario_sources(root) if path.stem == name), None)
    package = root / "__init__.py"
    if not root.is_dir() or root.is_symlink() or not package.is_file() or source is None:
        raise FileNotFoundError(f"RTL scenario not found: {name}")
    if package.is_symlink() or source.is_symlink():
        raise ValueError(f"unsafe RTL scenario source: {source}")
    if not is_scenario_module(source):
        raise ValueError(f"scenario {name} must define build()")
    module_name = "_flexsoc_scenarios_" + hashlib.sha256(str(root).encode()).hexdigest()[:16]
    # Never reuse modules from a previous authored revision within this process.
    for key in tuple(sys.modules):
        if key == module_name or key.startswith(module_name + "."):
            del sys.modules[key]
    # Generated model/regmap module names are top-based, not workspace-based.
    # Keep repeated CLI executions from accidentally reusing another run's map.
    # Only the canonical workspace layout supplies these import roots.
    # Standalone packages must not import sources from unrelated ancestors.
    import_roots: tuple[Path, ...] = ()
    support_root = None
    if root.parts[-4:] == ("dv", "rtl", "functional", "scenarios"):
        run = root.parents[3]
        import_roots = (run / "design/model", run / "design/rtl/csr/py")
        support_root = root.parent / "support"
        if support_root.is_symlink():
            raise ValueError(f"unsafe verification support: {support_root}")
        if support_root.is_dir():
            import_roots = (root.parent, *import_roots)
    related = {file.stem for directory in import_roots for file in directory.glob("*.py")}
    related.update(folder.name for directory in import_roots if directory.is_dir()
                   for folder in directory.iterdir() if folder.is_dir()
                   and (folder / "__init__.py").is_file())

    def authored_module(key: str) -> bool:
        """Match package descendants as well as conventional root modules."""
        return key.partition(".")[0] in related

    # The simulator already imported its own local support. Keep that identity;
    # framework validation must instead isolate support from other workspaces.
    if support_root is not None and Path(__file__).parent.resolve() == support_root.resolve():
        related.discard("support")
    saved = {key: sys.modules.pop(key) for key in tuple(sys.modules) if authored_module(key)}
    saved_path, saved_bytecode = sys.path[:], sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(directory) for directory in import_roots]
    try:
        spec = importlib.util.spec_from_file_location(
            module_name, package, submodule_search_locations=[str(root)])
        if spec is None or spec.loader is None:
            raise ValueError(f"could not load authored scenario package: {root}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        qualified = ".".join(source.relative_to(root).with_suffix("").parts)
        candidate = __import__(f"{module_name}.{qualified}", fromlist=["build"])
        if not callable(getattr(candidate, "build", None)):
            raise ValueError(f"scenario {name} must define build()")
        scenario = candidate.build() if seed is None else candidate.build(seed=seed)
        local = sys.modules.get("support.scenario")
        allowed = (Scenario,)
        if (support_root is not None and local is not None and
                Path(local.__file__).parent.resolve() == support_root.resolve()):
            allowed += (local.Scenario,)
    finally:
        for module_key in tuple(sys.modules):
            if authored_module(module_key):
                sys.modules.pop(module_key, None)
        sys.modules.update(saved)
        sys.path[:] = saved_path
        sys.dont_write_bytecode = saved_bytecode
    if not isinstance(scenario, allowed) or scenario.name != name:
        raise ValueError(f"scenario {name} must build Scenario({name!r})")
    scenario.validate()
    return scenario
