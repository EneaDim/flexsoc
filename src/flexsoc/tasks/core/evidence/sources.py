"""Deterministic inventories of authored sources, shared by producers and Evidence."""
from __future__ import annotations

from pathlib import Path
from flexsoc.tasks.config.context import Workspace

LANGUAGE_SUFFIXES = {"python": {".py"}, "c": {".c", ".h"}, "octave": {".m"}}
DATA_SUFFIXES = {".json", ".yaml", ".yml", ".hjson", ".toml", ".txt", ".csv", ".npy", ".npz"}
GENERATED_DIRECTORIES = {"__pycache__", "results", "build", "dist", "sim_build"}


def authored_files(root: Path, suffixes: set[str] | None, *, excluded: set[str] = GENERATED_DIRECTORIES) -> tuple[Path, ...]:
    """Walk only regular authored files, never following symlinks or caches."""
    if any(path.is_symlink() for path in (root, *root.parents)):
        raise ValueError(f"unsafe authored source directory: {root}")
    if not root.exists():
        return ()
    if not root.is_dir():
        raise ValueError(f"authored source root is not a directory: {root}")
    files = []

    def walk(directory: Path) -> None:
        """Check every visible entry before descending into a source directory."""
        for path in sorted(directory.iterdir()):
            if path.name.startswith(".") or path.name in excluded:
                continue
            if path.is_symlink():
                raise ValueError(f"unsafe authored source path: {path}")
            if path.is_dir():
                walk(path)
            elif suffixes is None or path.suffix in suffixes:
                if not path.is_file():
                    raise ValueError(f"authored source is not a regular file: {path}")
                files.append(path)

    walk(root)
    return tuple(sorted(files))


def spec_files(root: Path) -> tuple[Path, ...]:
    """Discover all visible regular authored Spec files, regardless of format."""
    return authored_files(root, None, excluded=set())


def customer_files(root: Path, files: tuple[Path, ...]) -> tuple[Path, ...]:
    """Select the conventional customer document or customer document tree."""
    return tuple(path for path in files if path == root / "cds.md" or
                 path.is_relative_to(root / "cds"))


def model_files(root: Path, languages: tuple[str, ...] | None = None) -> tuple[Path, ...]:
    """Inventory all authored bytes, or select language sources for a native runner."""
    suffixes = None if languages is None else DATA_SUFFIXES.union(*(LANGUAGE_SUFFIXES[lang] for lang in languages))
    return authored_files(root, suffixes, excluded=GENERATED_DIRECTORIES | {"reports"})


def rtl_scenario_files(root: Path) -> tuple[Path, ...]:
    """Track scenario packages, local support and their authored data."""
    return authored_files(root, None) + authored_files(root.parent / "support", None)


def rtl_tb_files(root: Path) -> tuple[Path, ...]:
    """Inventory TB sources and shared local support, excluding simulator products."""
    files = authored_files(root, None, excluded=GENERATED_DIRECTORIES | {
        "results.xml", "coverage.dat", "wave.fst", "wave.vcd"})
    if (root.name == "cocotb" and root.parent.name == "tb" and
            root.parent.parent.parent.name == "interfaces"):
        files += authored_files(root.parents[3] / "support", None)
    return files


def csr_files(root: Path) -> tuple[Path, ...]:
    """Discover flat authored HJSON banks, never generated collateral."""
    if any(path.is_symlink() for path in (root, *root.parents)):
        raise ValueError(f"unsafe CSR source directory: {root}")
    if not root.exists():
        return ()
    if not root.is_dir():
        raise ValueError(f"CSR source root is not a directory: {root}")
    files = tuple(sorted(path for path in root.glob("*.hjson") if not path.name.startswith(".")))
    if any(path.is_symlink() or not path.is_file() for path in files):
        raise ValueError(f"unsafe HJSON source in {root}")
    return files


def rtl_core_files(root: Path) -> tuple[Path, ...]:
    """Inventory every authored RTL file, including headers and data."""
    return authored_files(root, None)


def model_inventory(run: Path) -> tuple[Path, ...]:
    """Track the complete model tree and available SoC model dependencies."""
    from flexsoc.tasks.design.soc.verification import model_inputs

    files = model_files(run / "design/model")
    return files + (model_inputs(run) if files else ())


def rtl_model_inventory(run: Path) -> tuple[Path, ...]:
    """Track optional Python models and their potentially mixed-language dependencies."""
    from flexsoc.tasks.design.soc.verification import model_inputs

    files = model_files(run / "design/model")
    # Preserve the existing optional Python/data prerequisite while tracking
    # the complete model closure when a Python scenario may consume it.
    if any(path.suffix in LANGUAGE_SUFFIXES["python"] | DATA_SUFFIXES for path in files):
        return files + model_inputs(run)
    return ()


def authored_inventory(run: Path, stage: str, state: str) -> tuple[Path, ...]:
    """Resolve existing recursive source contracts without invoking a producer."""
    tests = run / "dv/model"
    scenarios = run / "dv/rtl/functional/scenarios"
    if stage == "dv/reports/model":
        return spec_files(run / "spec") + model_inventory(run) + model_files(tests)
    if stage in {"spec", "trace"} or stage.startswith("trace_l2/"):
        return spec_files(run / "spec")
    if stage == "design/rtl/csr" or stage.startswith("design/rtl/csr/"):
        return csr_files(run / "design/rtl/csr")
    if stage == "design/rtl" and state == "ACCEPTED":
        return rtl_core_files(run / "design/rtl/core")
    if stage.startswith("design/rtl/interfaces/") and state == "RECORDED":
        interface = stage.rsplit("/", 1)[-1]
        seed = Workspace(run).metadata / "rtl" / interface / "inputs.f"
        if any(path.is_symlink() for path in (seed, *seed.parents) if path.is_relative_to(run)):
            raise ValueError(f"unsafe RTL source seed: {seed}")
        return (rtl_core_files(run / "design/rtl/core") + csr_files(run / "design/rtl/csr")
                + ((seed,) if seed.exists() or seed.is_symlink() else ()))
    if stage == "design/model":
        return model_inventory(run)
    if stage in {"dv/model", "dv/model/accepted"}:
        sources = model_files(tests)
        if stage == "dv/model" and state == "RECORDED":
            sources += model_inventory(run)
        return sources
    if stage.startswith("dv/rtl/tb/"):
        interface = stage.split("/")[3]
        return rtl_tb_files(run / "dv/rtl/functional/interfaces" / interface / "tb/cocotb")
    if stage == "dv/rtl/functional":
        return rtl_scenario_files(scenarios)
    if stage.startswith(("dv/rtl/functional/scenario/", "dv/rtl/functional/execution/")):
        inventory = rtl_scenario_files(scenarios) + rtl_model_inventory(run)
        if stage.startswith("dv/rtl/functional/execution/"):
            interface = stage.split("/")[4]
            inventory += rtl_tb_files(run / "dv/rtl/functional/interfaces" / interface / "tb/cocotb")
        return inventory
    return ()
