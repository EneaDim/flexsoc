"""Resolve recorded RTL source identities against the selected roots."""
from pathlib import Path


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
