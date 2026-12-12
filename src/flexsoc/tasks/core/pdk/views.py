"""Resolve explicit technology views and their relocatable content identities."""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.pdk.catalogue import CATALOGUE, PDKSpec
from flexsoc.tasks.core.pdk.liberty import cell_interfaces


def absolute_path(value: str) -> Path:
    """Require literal absolute paths safe in the native Tcl, Make and Yosys scripts."""
    if not isinstance(value, str) or not re.fullmatch(r"/[A-Za-z0-9_./+\-]+", value):
        raise ValueError(f"expected an absolute path without whitespace or shell metacharacters: {value!r}")
    return Path(value)


def executable(name: str) -> Path:
    """Resolve a required real executable without downloading or installing it."""
    path = shutil.which(name)
    if path is None:
        raise ValueError(f"required executable unavailable: {name}; check fx doctor --show")
    return Path(path).absolute()


def installation_root(name: str) -> Path:
    """Resolve a shell-local installation root without machine-specific defaults."""
    value = os.environ.get(name)
    if not value:
        raise ValueError(f"set {name} to the absolute installation path")
    return absolute_path(value)


def source_revision(root: Path) -> str | None:
    """Read installed source provenance without invoking Git or requiring a checkout."""
    git = root / ".git"
    head = git / "HEAD"
    value = head.read_text(encoding="utf-8").strip() if head.is_file() else ""
    if value.startswith("ref: refs/"):
        name = value.removeprefix("ref: ")
        path = PurePosixPath(name)
        if ".." not in path.parts and not path.is_absolute():
            ref = git / path
            value = ref.read_text(encoding="utf-8").strip() if ref.is_file() else ""
            packed = git / "packed-refs"
            if not value and packed.is_file():
                for line in packed.read_text(encoding="utf-8").splitlines():
                    if line.endswith(" " + name):
                        value = line.split(" ", 1)[0]
                        break
    if re.fullmatch(r"[0-9a-f]{40}", value):
        return value
    # The frozen container deliberately ships flow/ without .git. Its existing
    # build provenance file is trusted only for its matching installation root.
    prefix = os.environ.get("FLEXSOC_TOOLCHAIN")
    if prefix and root == Path(prefix) / "share/orfs":
        marker = Path(prefix) / ".flexsoc/orfs.ref"
        if marker.is_file():
            value = marker.read_text(encoding="utf-8").strip()
            if re.fullmatch(r"[0-9a-f]{40}", value):
                return value
    return None


def model_path(reference: str, orfs: Path) -> Path:
    """Resolve a relative cell-model reference without allowing traversal."""
    if not isinstance(reference, str) or ":" not in reference:
        raise ValueError("cell model must be ORFS_ROOT:relative/path or PDK_ROOT:relative/path")
    variable, name = reference.split(":", 1)
    path = PurePosixPath(name)
    if (variable not in {"ORFS_ROOT", "PDK_ROOT"} or not name or path.is_absolute()
            or path.as_posix() != name or ".." in path.parts or path.suffix not in {".v", ".sv"}):
        raise ValueError(f"invalid relative cell model: {reference}")
    root = orfs if variable == "ORFS_ROOT" else installation_root(variable)
    return absolute_path(str(root / path))


def timing_liberty(reference: str, orfs: Path) -> Path:
    """Resolve an explicitly selected extra Liberty view within an installation root."""
    if not isinstance(reference, str) or ":" not in reference:
        raise ValueError("extra STA Liberty must be a root-relative reference")
    variable, name = reference.split(":", 1)
    path = PurePosixPath(name)
    if (variable not in {"ORFS_ROOT", "PDK_ROOT"} or not name or path.is_absolute()
            or path.as_posix() != name or ".." in path.parts or not name.endswith((".lib", ".lib.gz"))):
        raise ValueError(f"invalid extra STA Liberty: {reference}")
    root = orfs if variable == "ORFS_ROOT" else installation_root(variable)
    result = absolute_path(str(root / path))
    if not result.is_file() or not result.stat().st_size or not result.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"missing or escaped extra STA Liberty: {reference}")
    return result


@dataclass(frozen=True)
class Technology:
    """Resolve one portable PDK selection into consistent native tool inputs."""

    name: str
    spec: PDKSpec
    orfs_root: Path
    corners: dict[str, Path]
    mapping_corner: str
    setup_corner: str
    hold_corner: str
    cell_models: tuple[Path, ...]
    model_references: tuple[str, ...]
    timing_corners: dict[str, Path]
    extra_timing_references: dict[str, str]

    @classmethod
    def defaults(cls, name: str = "nangate45") -> dict:
        """Scaffold the logical technology selection without inspecting the host."""
        if name not in CATALOGUE or not CATALOGUE[name].corners:
            raise ValueError(f"technology {name!r} has no configured digital views")
        return {"pdk": name, "library": CATALOGUE[name].library, "mapping_corner": "typical",
                "setup_corner": "slow" if name == "ihp-sg13g2" else "typical",
                "hold_corner": "fast" if name == "ihp-sg13g2" else "typical", "cell_models": [],
                "extra_sta_corners": {}}

    @classmethod
    def read(cls, data: dict, *, orfs_root: Path | None = None) -> Technology:
        """Require explicit existing Liberty, LEF and physical platform views."""
        required_keys = {"pdk", "library", "mapping_corner", "setup_corner", "hold_corner", "cell_models"}
        if not isinstance(data, dict) or not required_keys <= data.keys() or data.keys() - required_keys - {"extra_sta_corners"}:
            raise ValueError("invalid PDK settings; use fx pdk --setup")
        name = data["pdk"]
        if not isinstance(name, str) or name not in CATALOGUE or not CATALOGUE[name].corners:
            raise ValueError(f"technology {name!r} has no configured digital views")
        spec = CATALOGUE[name]
        if data["library"] != spec.library:
            raise ValueError(f"{name} requires library {spec.library}")
        root = orfs_root if orfs_root is not None else installation_root("ORFS_ROOT")
        platform = root / "flow/platforms" / spec.platform
        available = dict(spec.corners)
        selected = (data["mapping_corner"], data["setup_corner"], data["hold_corner"])
        if any(not isinstance(key, str) or key not in available for key in selected):
            raise ValueError(f"unsupported corner; select from {', '.join(available)}")
        corners = {key: platform / available[key] for key in sorted(set(selected))}
        if not isinstance(data["cell_models"], list):
            raise ValueError("cell_models must be a list of relative references")
        models = tuple(model_path(ref, root) for ref in data["cell_models"])
        if len(set(models)) != len(models):
            raise ValueError("duplicate cell model references")
        # Signoff covers every catalogue view; physical implementation remains
        # limited to its explicitly selected, coherent ORFS library set.
        timing = {key: platform / value for key, value in available.items()}
        extras = data.get("extra_sta_corners", {})
        if not isinstance(extras, dict) or any(not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", key)
                or key in available for key in extras):
            raise ValueError("extra STA corner names must be distinct from catalogue corners")
        timing.update({key: timing_liberty(value, root) for key, value in extras.items()})
        if len(set(timing.values())) != len(timing):
            raise ValueError("duplicate STA Liberty references")
        tech = cls(name, spec, root, corners, *selected, models, tuple(data["cell_models"]), timing, extras)
        required = (tech.makefile, platform / "config.mk", *timing.values(),
                    *(platform / name for name in spec.lef), platform / "rcx_patterns.rules", *models)
        for path in required:
            if not path.is_file() or path.stat().st_size == 0:
                raise ValueError(f"missing technology input: {path}")
        if not any(path.is_file() and path.stat().st_size for path in (platform / "gds").glob("*.gds")):
            raise ValueError(f"missing technology input: {platform / 'gds'}/*.gds")
        return tech

    def validate_extra_timing_views(self) -> None:
        """Require matching mapping-cell signal interfaces before accepting extra STA corners."""
        if not self.extra_timing_references:
            return
        baseline = cell_interfaces(self.liberty)
        for name in self.extra_timing_references:
            candidate = cell_interfaces(self.timing_corners[name])
            incompatible = sorted(cell for cell, pins in baseline.items() if candidate.get(cell) != pins)
            if incompatible:
                raise ValueError(f"STA corner {name} has incompatible mapping-cell interfaces: {', '.join(incompatible[:10])}")

    @property
    def platform(self) -> str:
        """Return the selected ORFS platform name."""
        return self.spec.platform

    @property
    def liberty(self) -> Path:
        """Return the selected mapping Liberty."""
        return self.corners[self.mapping_corner]

    @property
    def repair_liberty(self) -> Path:
        """Use the same cell library for mapping and pre-placement repair."""
        return self.liberty

    @property
    def makefile(self) -> Path:
        """Return the selected native ORFS flow entry point."""
        return self.orfs_root / "flow/Makefile"

    @property
    def platform_dir(self) -> Path:
        """Return the selected native platform directory."""
        return self.orfs_root / "flow/platforms" / self.platform

    def files(self) -> tuple[Path, ...]:
        """Inventory platform views and native flow scripts consumed by ASIC stages."""
        flow = self.makefile.parent
        paths = {self.makefile, *self.timing_corners.values(), *self.cell_models}
        paths.update(path for root in (self.platform_dir, flow / "scripts", flow / "util")
                     for path in root.rglob("*") if path.is_file())
        paths.update(path for path in flow.glob("*.mk") if path.is_file())
        return tuple(sorted(paths))

    def inventory(self) -> dict:
        """Fingerprint actual files with root-relative keys and no host paths."""
        references = {**dict(zip(self.cell_models, self.model_references)),
                      **{self.timing_corners[key]: ref for key, ref in self.extra_timing_references.items()}}
        hashes = {}
        for path in self.files():
            key = references.get(path)
            if key is None:
                key = "ORFS_ROOT:" + path.relative_to(self.orfs_root).as_posix()
            hashes[key] = EvidenceStore.sha256(path.resolve(strict=True))
        # JSON normalization keeps the in-memory catalogue equal to the sealed JSON.
        spec = json.loads(json.dumps(asdict(self.spec)))
        return {"pdk": self.name, "spec": spec, "source_revision": source_revision(self.orfs_root), "files": hashes}


def accepted_technology(store: EvidenceStore) -> Technology:
    """Consume only current accepted technology views in the selected workspace."""
    entry = store.inspect_one("pdk")
    if (entry.state, entry.freshness, entry.integrity) != ("ACCEPTED", "CLEAN", "VERIFIED"):
        raise ValueError("PDK not ACCEPTED/CLEAN/VERIFIED; run fx pdk --setup and --validate")
    selection = store.checked_file("pdk/settings.json")
    manifest = store.checked_file("pdk/views.json")
    if set(entry.inputs) != {"pdk/settings.json", "pdk/views.json"}:
        raise ValueError("invalid PDK evidence inventory; run fx pdk --validate")
    tech = Technology.read(store.read_json(selection))
    if tech.inventory() != store.read_json(manifest):
        raise ValueError("PDK views are stale; inspect fx pdk --show and explicitly validate")
    return tech
