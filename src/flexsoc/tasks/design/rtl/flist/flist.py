"""Generate a Slang-resolved source closure for one RTL interface."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from flexsoc.tasks.config.config import Workspace, repository_root, rtl_core_selection
from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.core.evidence.store import EvidenceStore

from flexsoc.tasks.core.evidence.sources import rtl_core_files

from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES, rtl_top_path


@dataclass(frozen=True)
class FilelistRequest:
    """Identify the selected run, interface and public filelist operation."""

    action: str = "summary"
    run_dir: Path | None = None
    interface: str = "reg_iface"
    force: bool = False
    project_root: Path | None = None


@dataclass(frozen=True)
class FilelistResult:
    """Describe one saved dependency closure and its production Evidence."""

    action: str
    interface: str
    top: str
    path: Path
    sources: tuple[Path, ...]
    includes: tuple[Path, ...]
    status: str
    freshness: str
    integrity: str
    version: str = ""
    native_lines: tuple[str, ...] = ()
    seed: Path | None = None

    def as_dict(self) -> dict[str, object]:
        """Provide the complete structured result without side effects."""
        return {"action": self.action, "interface": self.interface, "top": self.top,
                "path": str(self.path), "status": self.status,
                "evidence_state": "INVALID" if self.status == "CORRUPT" else self.status,
                "freshness": self.freshness,
                "integrity": self.integrity, "version": self.version,
                "seed": str(self.seed) if self.seed is not None else None,
                "sources": [str(source) for source in self.sources],
                "include_dirs": [str(source) for source in self.includes]}


# Recorded path identities and authored source seed.

class SourcePaths:
    """Map a recorded workspace and repository to their current locations.

    Absolute paths in native reports identify the original execution, not a
    search path. Never try the original workspace or match files by basename.
    """

    def __init__(self, run: Path, project: Path, top: Path, sources: dict, includes: dict):
        """Recover the source roots from the recorded top and library namespaces."""
        self.run = run
        self.project = project
        relative = top.relative_to(run)
        candidates = [Path(name) for name in sources
                      if Path(name).parts[-len(relative.parts):] == relative.parts]
        if len(candidates) != 1:
            raise ValueError("recorded source closure must identify exactly one top")
        self.origin = candidates[0].parents[len(relative.parts) - 1]
        if self.origin == Path("/"):
            raise ValueError("unsafe recorded workspace root")
        roots = set()
        for name in (*sources, *includes):
            path = Path(name)
            if path.is_relative_to(self.origin):
                continue
            matches = [i for i in range(len(path.parts)) if
                       path.parts[i:i+1] == ("vendor",) or
                       path.parts[i:i+2] == ("src", "flexsoc") or
                       path.parts[i:i+3] in (("hw", "ips", "pkgs"),
                                             ("hw", "ips", "prim"),
                                             ("hw", "ips", "prim_opentitan"))]
            if len(matches) == 1:
                roots.add(Path(*path.parts[:matches[0]]))
            elif not matches and path.is_relative_to(project):
                roots.add(project)
            else:
                raise ValueError(f"unresolved recorded repository source: {name}")
        if len(roots) > 1:
            raise ValueError("recorded closure contains ambiguous repository roots")
        self.original_project = next(iter(roots), project)

    def resolve(self, name: str) -> Path:
        """Resolve one exact recorded path without traversing symlinks."""
        original = Path(name)
        if not original.is_absolute() or '..' in original.parts or original.as_posix() != name:
            raise ValueError(f"unsafe recorded source: {name}")
        if original.is_relative_to(self.origin):
            root, relative = self.run, original.relative_to(self.origin)
        elif original.is_relative_to(self.original_project):
            root, relative = self.project, original.relative_to(self.original_project)
        else:
            raise ValueError(f"source outside recorded roots: {name}")
        path = root / relative
        if any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(root)):
            raise ValueError(f"unsafe relocated source: {path}")
        return path

    def lines(self, listing: str, sources: dict) -> tuple[str, ...]:
        """Resolve every native argument, preserving source and include ordering."""
        result, seen = [], set()
        for line in listing.splitlines():
            if line.startswith("+incdir+"):
                directory = self.resolve(line.removeprefix("+incdir+"))
                if not directory.is_dir():
                    raise ValueError(f"missing include root: {directory}")
                result.append(f"+incdir+{directory}")
            elif line in sources and line not in seen:
                seen.add(line)
                result.append(str(self.resolve(line)))
            else:
                raise ValueError(f"invalid recorded filelist entry: {line!r}")
        if seen != set(sources):
            raise ValueError("filelist does not match recorded sources")
        return tuple(result)


def rtl_libraries(project: Path) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    """Use available pinned libraries without requiring unrelated protocols."""
    pulp = project / "vendor/pulp"
    candidates = (*tuple(project / "hw/ips" / name for name in ("pkgs", "prim", "prim_opentitan")),
                  project / "vendor/lowrisc_ip/ip/tlul/rtl",
                  *tuple(pulp / name / "src" for name in ("common_cells", "axi", "register_interface")))
    extra = tuple(pulp / name / "include" for name in ("common_cells", "axi", "register_interface"))
    for path in (*candidates, *extra):
        if path.is_symlink():
            raise ValueError(f"unsafe RTL library: {path}")
    return tuple(path for path in candidates if path.is_dir()), tuple(path for path in extra if path.is_dir())


def read_source_seed(run: Path, seed: Path) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    """Read an optional ordered run-relative RTL input list, not a resolved closure."""
    if any(path.is_symlink() for path in (seed, *seed.parents)
           if path.is_relative_to(run)):
        raise ValueError(f"unsafe source seed: {seed}")
    if not seed.exists():
        return (), ()
    sources, includes = [], []
    for raw in seed.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        include = line.startswith("+incdir+")
        relative = Path(line.removeprefix("+incdir+") if include else line)
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError(f"source seed requires run-relative paths: {line}")
        path = run / relative
        if (any(p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(run)) or
                (not path.is_dir() if include else not path.is_file() or path.suffix not in {".sv", ".v"})):
            raise ValueError(f"missing or unsafe source seed entry: {line}")
        target = includes if include else sources
        if path not in target:
            target.append(path)
    return tuple(sources), tuple(includes)


class Filelist:
    """Resolve and verify a recorded RTL source closure without running a producer."""

    def __init__(self, run_dir: Path | None, interface: str, project_root: Path | None = None):
        """Locate the active run and selected interface without mutating either."""
        self.interface = interface
        if interface not in RTL_INTERFACES:
            raise ValueError("unsupported RTL interface")
        self.run_dir = Workspace(run_dir).root
        self.project = repository_root(project_root)
        self.settings = Workspace(self.run_dir).metadata / "settings.json"
        if self.settings.is_symlink() or not self.settings.is_file():
            raise FileNotFoundError(f"run configuration missing: {self.settings}")
        config = json.loads(self.settings.read_text(encoding="utf-8"))
        self.top = config["name"]
        core_file, _ = rtl_core_selection(config)
        self.core = self.run_dir / "design/rtl/core" / core_file
        self.variant = self.run_dir / "design/rtl/interfaces" / interface
        self.entry = rtl_top_path(self.run_dir, config, interface)
        self.seed = Workspace(self.run_dir).metadata / "rtl" / interface / "inputs.f"
        self.folder = self.variant / "flist"
        self.path = self.folder / "rtl.f"
        self.manifest = self.folder / "rtl.f.json"
        self.log = self.folder / "slang.log"
        self.stage = f"design/rtl/flist/{interface}"

    def explicit_sources(self, seed_sources: tuple[Path, ...] = ()) -> list[Path]:
        """Return the ordered authored source units passed explicitly to Slang."""
        positions = list(seed_sources)
        if not self.seed.exists():
            if self.core.is_symlink():
                raise ValueError(f"unsafe RTL core: {self.core}")
            if self.core.is_file():
                positions.append(self.core)
            positions.extend(path for path in rtl_core_files(self.run_dir / "design/rtl/core")
                             if path.suffix in {".sv", ".v"})
            if self.interface != "direct":
                positions = [*sorted((self.run_dir / "design/rtl/csr/rtl").glob("*_reg_pkg.sv")),
                             *sorted((self.variant / "csr").glob("*_axi_lite_pkg.sv")), *positions]
        return list(dict.fromkeys([*positions, self.entry]))

    def inspect(self, action: str = "summary") -> FilelistResult:
        """Read the saved closure and Evidence, without invoking Slang."""
        entry = EvidenceStore(self.run_dir).inspect_one(self.stage)
        if not self.path.is_file() or not self.manifest.is_file():
            return FilelistResult(action, self.interface, self.top, self.path,
                                  (), (), "MISSING", entry.freshness, entry.integrity)
        if any(file.is_symlink() for file in (self.path, self.manifest, self.log)):
            raise ValueError("unsafe filelist result")
        data = json.loads(self.manifest.read_text(encoding="utf-8"))
        if data.get("schema") != 1 or data.get("interface") != self.interface or data.get("top") != self.top:
            raise ValueError("filelist manifest does not match the selected run/interface")
        required = {path.relative_to(self.run_dir).as_posix() for path in (self.path, self.manifest, self.log)}
        damaged = (self.digest(self.path) != data.get("filelist_sha256") or
                   bool(entry.changes.keys() & entry.outputs.keys()) or
                   (entry.state == "RECORDED" and not required <= entry.outputs.keys()))
        sources, includes, lines = (), (), ()
        missing = False
        try:
            roots = self.source_paths()
            sources = tuple(roots.resolve(name) for name in data["sources"])
            includes = tuple(roots.resolve(name) for name in data["includes"])
            lines = roots.lines(self.path.read_text(encoding="utf-8"), data["sources"])
            missing = any(self.digest(roots.resolve(name)) != sha
                          for group in ("sources", "includes") for name, sha in data[group].items())
        except (OSError, ValueError, KeyError, TypeError):
            missing = True
        # A newly added or removed explicit seed changes the technical input.
        if (any(path.is_symlink() for path in (self.seed, *self.seed.parents)
                if path.is_relative_to(self.run_dir)) or
                data.get("source_seed_sha256") != self.digest(self.seed)):
            missing = True
        if not self.seed.exists() and entry.state == "RECORDED":
            try:
                missing |= any(path.relative_to(self.run_dir).as_posix() not in entry.inputs
                               for path in self.explicit_sources())
            except (OSError, ValueError):
                missing = True
        status = ("CORRUPT" if damaged or entry.integrity == "CORRUPT" else
                  "STALE" if missing or entry.freshness == "STALE" else
                  "CLEAN" if entry.state == "RECORDED" and entry.integrity == "VERIFIED" else "MISSING")
        return FilelistResult(action, self.interface, self.top, self.path,
                              sources, includes, status, entry.freshness, entry.integrity,
                              data.get("version", ""), lines)

    def source_paths(self) -> SourcePaths:
        """Recover the recorded roots for other consumers of the sealed closure."""
        data = json.loads(self.manifest.read_text(encoding="utf-8"))
        return SourcePaths(self.run_dir, self.project, self.entry,
                           data["sources"], data["includes"])


    @contextmanager
    def native_filelist(self):
        """Expose a verified execution filelist without modifying sealed artifacts."""
        result = self.inspect()
        if result.status != "CLEAN":
            raise ValueError(f"filelist is {result.status}; run fx flist --run")
        content = "\n".join(result.native_lines) + "\n"
        if content == self.path.read_text(encoding="utf-8"):
            yield self.path
            return
        with tempfile.TemporaryDirectory(prefix="flexsoc-flist-") as temporary:
            path = Path(temporary) / "rtl.f"
            path.write_text(content, encoding="utf-8")
            yield path

    def digest(self, path: Path) -> str | None:
        """Hash only regular source files without following symlinks."""
        if path.is_symlink() or not path.is_file():
            return None
        return EvidenceStore.sha256(path)



def write_artifact(path: Path, content: str) -> None:
    """Publish a complete result with atomic replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                     prefix=".flist-", delete=False) as stream:
        candidate = Path(stream.name)
        stream.write(content)
    try:
        os.replace(candidate, path)
    finally:
        candidate.unlink(missing_ok=True)


class FilelistTask(InternalTask[FilelistResult]):
    """Own explicit Slang closure generation and stage dispatch."""

    def __init__(self, request: FilelistRequest):
        """Bind the requested operation to its source closure."""
        self.request = request
        self.filelist = Filelist(request.run_dir, request.interface, request.project_root)

    def run(self) -> FilelistResult:
        """Prepare authored input, validate it, or inspect a resolved closure."""
        action = self.request.action
        if action == "run":
            return self.generate_filelist()
        if action == "setup":
            return self.setup()
        if action not in ("summary", "show", "validate"):
            raise ValueError(f"unknown filelist action: {action}")
        result = self.filelist.inspect(action)
        if action == "validate":
            closure = self.filelist
            if result.status == "CLEAN":
                EvidenceStore(closure.run_dir).revalidate_record(closure.stage)
            elif result.status == "STALE" or (result.status == "MISSING" and not any(
                    path.exists() or path.is_symlink() for path in (closure.path, closure.manifest, closure.log))):
                # Validation of changed authored source selection requires a new
                # Slang resolution, not just a replacement of output hashes.
                self.generate_filelist(replace_existing=True)
            else:
                raise ValueError(f"filelist is {result.status}; regenerate with fx flist --run --force")
            result = closure.inspect(action)
            if result.status != "CLEAN":
                raise ValueError(f"filelist validation did not produce current Evidence: {result.status}")
        return replace(result, seed=self.filelist.seed)

    def setup(self) -> FilelistResult:
        """Create a reviewable source seed, preserving any existing authored edit."""
        closure = self.filelist
        seed = closure.seed
        if any(path.is_symlink() for path in (seed, *seed.parents) if path.is_relative_to(closure.run_dir)):
            raise ValueError(f"unsafe source seed: {seed}")
        if not seed.exists():
            top = closure.entry
            if not top.is_file() or any(p.is_symlink() for p in (top, *top.parents)
                                        if p.is_relative_to(closure.run_dir)):
                raise FileNotFoundError(f"generate the RTL top first: {top}")
            # The selected top is always appended by the resolver. The seed
            # owns only explicit run-local source units and optional includes.
            entries = [p.relative_to(closure.run_dir).as_posix() for p in closure.explicit_sources() if p != top]
            write_artifact(seed, "# Ordered RTL sources; paths are workspace-relative.\n"
                           "# Add +incdir+PATH for an authored include directory.\n"
                           "# The selected top and library search are automatic.\n"
                           + "".join(f"{entry}\n" for entry in entries))
        elif not seed.is_file():
            raise ValueError(f"unsafe source seed: {seed}")
        return replace(closure.inspect("setup"), seed=seed)

    def generate_filelist(self, *, replace_existing: bool = False) -> FilelistResult:
        """Resolve the actual RTL inputs with Slang and record the produced closure."""
        closure = self.filelist
        self.check_paths((closure.path, closure.manifest, closure.log))
        if (closure.path.exists() or closure.manifest.exists()) and not (self.request.force or replace_existing):
            raise FileExistsError(f"filelist already exists; use --force: {closure.path}")
        top_file = closure.entry
        if not top_file.is_file() or any(p.is_symlink() for p in (top_file, *top_file.parents)
                                         if p.is_relative_to(closure.run_dir)):
            raise FileNotFoundError(f"generate the {self.request.interface} RTL top first: {top_file}")
        roots, extra = rtl_libraries(closure.project)
        seed_sources, seed_includes = read_source_seed(closure.run_dir, closure.seed)
        closure.variant.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".flist-", dir=closure.variant) as temporary:
            module_deps = Path(temporary) / "modules"
            include_deps = Path(temporary) / "includes"
            search = []
            for folder in (closure.variant, closure.variant / "csr", closure.run_dir / "design/rtl/csr/rtl",
                           closure.run_dir / "design/rtl/core", *roots):
                if folder.is_dir():
                    search.extend((f"-I{folder}", "--libdir", str(folder), "--libdir", str(folder / "...")))
            search.extend(f"-I{folder}" for folder in (*seed_includes, *extra))
            # A source seed is optional. Existing generated IPs can still
            # use the conventional core entry and local library discovery.
            positions = closure.explicit_sources(seed_sources)
            command = ["slang", "--top", closure.top, "--timescale=1ns/1ps", *search,
                       "--Mmodule", str(module_deps), "--Minclude", str(include_deps),
                       "--depfile-trim", "--depfile-sort", *(str(file) for file in positions)]
            try:
                completed = ExecutionContext.current().processes.run(command, cwd=closure.project, timeout=180,
                                           capture_output=True, text=True, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise RuntimeError(f"Slang closure unavailable: {exc}") from exc
            if completed.returncode != 0:
                raise RuntimeError(f"Slang closure failed ({completed.returncode}): "
                                   f"{(completed.stderr or completed.stdout)[-1400:]}")
            if not module_deps.is_file() or not include_deps.is_file():
                raise ValueError("Slang did not produce dependency files")
            sources = self.deps(module_deps)
            includes = self.deps(include_deps)
            if top_file not in sources:
                raise ValueError("Slang closure does not include the selected top")
            # Slang may omit unused explicit definitions from a trimmed closure.
            # Retain interface declarations needed by the downstream simulator.
            adapter = closure.project / "vendor/pulp/register_interface/src/axi_lite_to_reg.sv"
            if adapter in sources:
                for relative in ("vendor/pulp/axi/src/axi_intf.sv",
                                 "vendor/pulp/register_interface/src/reg_intf.sv"):
                    dependency = closure.project / relative
                    if not dependency.is_file():
                        raise FileNotFoundError(f"AXI-Lite interface unavailable: {dependency}")
                    if dependency not in sources:
                        sources.insert(sources.index(adapter), dependency)
            include_dirs = list(dict.fromkeys([*seed_includes,
                *(extra if adapter in sources else ()),
                *(root for root in extra if any(file.is_relative_to(root) for file in includes)),
                *(file.parent for file in includes)]))
            lines = [*(f"+incdir+{folder}" for folder in include_dirs), *(str(file) for file in sources)]
            version_process = ExecutionContext.current().processes.run(["slang", "--version"], cwd=closure.project,
                                             timeout=15, capture_output=True, text=True, check=False)
            if version_process.returncode != 0:
                raise RuntimeError("Slang --version failed")
            version = (version_process.stdout or version_process.stderr).strip().splitlines()[0]
            listing = "\n".join(lines) + "\n"
            snapshot = {"schema": 1, "interface": self.request.interface, "top": closure.top,
                        "version": version, "sources": {str(file): closure.digest(file) for file in sources},
                        "includes": {str(file): closure.digest(file) for file in includes},
                        "filelist_sha256": hashlib.sha256(listing.encode()).hexdigest(),
                        "source_seed_sha256": closure.digest(closure.seed)}
            write_artifact(closure.path, listing)
            write_artifact(closure.manifest, json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
            write_artifact(closure.log, f"$ {' '.join(command)}\n{completed.stdout}\n{completed.stderr}\n")
        inputs = {str(file.relative_to(closure.run_dir)) if file.is_relative_to(closure.run_dir)
                  else str(file.relative_to(closure.project)): file for file in sources if file.is_relative_to(closure.run_dir)
                  or file.is_relative_to(closure.project)}
        for file in includes:
            if file.is_relative_to(closure.run_dir):
                inputs[str(file.relative_to(closure.run_dir))] = file
            elif file.is_relative_to(closure.project):
                inputs[str(file.relative_to(closure.project))] = file
        # Evidence cannot fingerprint files outside the run: the manifest
        # retains external vendor hashes, while Evidence seals local inputs.
        local = {name: file for name, file in inputs.items() if file.is_relative_to(closure.run_dir)}
        for file in (closure.settings, *positions, closure.seed):
            if file.is_file() and file.is_relative_to(closure.run_dir):
                local[file.relative_to(closure.run_dir).as_posix()] = file
        EvidenceStore(closure.run_dir).publish("record", closure.stage, local, {str(file.relative_to(closure.run_dir)): file for file in (closure.path, closure.manifest, closure.log)})
        return closure.inspect("run")

    def deps(self, path: Path) -> list[Path]:
        """Read an ordered Slang dependency file and reject unsafe paths."""
        files: list[Path] = []
        for raw in path.read_text(encoding="utf-8").splitlines():
            name = raw.strip()
            if not name or name.startswith("#"):
                continue
            original = Path(name) if Path(name).is_absolute() else self.filelist.project / name
            if original.is_symlink():
                raise ValueError(f"unsafe Slang dependency: {original}")
            candidate = original.resolve()
            if (not candidate.is_file() or not (candidate.is_relative_to(self.filelist.run_dir)
                                               or candidate.is_relative_to(self.filelist.project))):
                raise ValueError(f"invalid Slang dependency: {candidate}")
            if candidate not in files:
                files.append(candidate)
        return files

    def check_paths(self, paths: tuple[Path, ...]) -> None:
        """Reject symlink output locations before creating any result."""
        for path in paths:
            if path.is_symlink() or any(parent.is_symlink() for parent in path.parents
                                       if parent == self.filelist.variant or self.filelist.variant in parent.parents):
                raise ValueError(f"unsafe output path: {path}")
