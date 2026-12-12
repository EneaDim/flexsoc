"""Explicitly acquire versioned technology sources without installing EDA tools."""
import re
import tempfile
from pathlib import Path

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.core.pdk.views import Technology, executable, installation_root, source_revision

ORFS_REPOSITORY = "https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts.git"


def fetch(name: str, revision: str) -> Path:
    """Fetch one exact commit, verify the views and publish a new ORFS root."""
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("--fetch requires a full lowercase 40-character ORFS commit via --revision")
    selection = Technology.defaults(name)
    root = installation_root("ORFS_ROOT")
    if root.exists() or root.is_symlink():
        raise ValueError(f"ORFS_ROOT already exists; refusing to replace {root}")
    root.parent.mkdir(parents=True, exist_ok=True)
    git = executable("git")
    runner = ExecutionContext.current().processes
    with tempfile.TemporaryDirectory(prefix=".flexsoc-orfs-", dir=root.parent) as temp:
        checkout = Path(temp) / "orfs"
        for args in (("init", str(checkout)), ("-C", str(checkout), "fetch", "--depth=1", ORFS_REPOSITORY, revision),
                     ("-C", str(checkout), "checkout", "--detach", "FETCH_HEAD")):
            result = runner.run([git, *args], capture_output=True, text=True, timeout=1800, check=False)
            if result.returncode:
                raise RuntimeError(f"ORFS fetch failed: {result.stderr.strip()}")
        result = runner.run([git, "-C", checkout, "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
        if result.returncode or result.stdout.strip() != revision:
            raise ValueError("fetched ORFS revision does not match the requested commit")
        Technology.read(selection, orfs_root=checkout)
        if root.exists() or root.is_symlink():
            raise ValueError(f"ORFS_ROOT appeared during fetch: {root}")
        checkout.rename(root)
    return root


# Ciel 2.6.1 identifies these builds by their upstream source commit.
CIEL_FAMILIES = ("sky130", "gf180mcu", "ihp-sg13g2")
GIT_REPOSITORIES = {
    "ihp-sg13g2": "https://github.com/IHP-GmbH/IHP-Open-PDK.git",
    "asap7": "https://github.com/The-OpenROAD-Project/asap7.git",
}


def require_revision(revision: str) -> str:
    """Reject mutable branches, tags and traversal before an installation is touched."""
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("a full lowercase 40-character source commit is required via --revision")
    return revision


def revision_root(name: str, provider: str, revision: str) -> Path:
    """Use immutable native Ciel store paths or a separate exact Git checkout."""
    require_revision(revision)
    root = installation_root("PDK_ROOT")
    if provider == "ciel" and name in CIEL_FAMILIES:
        return root / "ciel" / name / "versions" / revision
    if provider == "git" and name in GIT_REPOSITORIES:
        return root / "git" / name / revision
    raise ValueError(f"unsupported technology provider: {name}/{provider}")


def run_source(tool: str, args: tuple, *, timeout: int = 1800) -> str:
    """Run one explicit source operation through the existing process recorder."""
    result = ExecutionContext.current().processes.run([executable(tool), *args],
        capture_output=True, text=True, timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError(f"{tool} {args[0]} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def revisions(name: str, provider: str) -> dict:
    """Query available immutable Ciel versions or Git tag references on request."""
    if provider == "ciel" and name in CIEL_FAMILIES:
        root = installation_root("PDK_ROOT")
        text = run_source("ciel", ("ls-remote", "--pdk-family", name, "--pdk-root", str(root)))
        versions = text.splitlines()
        if not versions or any(not re.fullmatch(r"[0-9a-f]{40}", v) for v in versions):
            raise ValueError("unexpected Ciel revision inventory")
        return {"provider": provider, "revisions": versions}
    if provider == "git" and name in GIT_REPOSITORIES:
        lines = run_source("git", ("ls-remote", "--tags", GIT_REPOSITORIES[name])).splitlines()
        return {"provider": provider, "tag_refs": lines}
    raise ValueError(f"unsupported technology provider: {name}/{provider}")


def discover(name: str, provider: str, revision: str) -> dict:
    """Inventory actual installed views by stable paths; never guess a Liberty corner."""
    root = revision_root(name, provider, revision)
    pdk_root = installation_root("PDK_ROOT")
    if not root.is_dir() or root.is_symlink() or not root.resolve().is_relative_to(pdk_root.resolve()):
        raise ValueError(f"technology revision is not installed: {root}")
    if provider == "git" and source_revision(root) != revision:
        raise ValueError("installed Git revision does not match its directory identity")
    kinds = {"liberty": [], "lef": [], "gds": [], "verilog": [], "spice": []}
    for path in sorted(root.rglob("*")):
        if ".git" in path.relative_to(root).parts or not path.is_file():
            continue
        suffix = path.name.lower().removesuffix(".gz")
        kind = next((key for key, ends in (("liberty", (".lib",)), ("lef", (".lef",)),
            ("gds", (".gds",)), ("verilog", (".v", ".sv")), ("spice", (".spice", ".sp", ".cdl")))
            if suffix.endswith(ends)), None)
        if kind is not None and path.stat().st_size and path.resolve().is_relative_to(root.resolve()):
            kinds[kind].append("PDK_ROOT:" + path.relative_to(pdk_root).as_posix())
    return {"provider": provider, "revision": revision, "root": str(root), "views": kinds,
            "counts": {key: len(paths) for key, paths in kinds.items()}}


def installed(name: str) -> dict:
    """List local version directories without contacting the source provider."""
    import os
    if not os.environ.get("PDK_ROOT"):
        return {}
    root = installation_root("PDK_ROOT")
    result = {}
    for provider, supported, folder in (("ciel", CIEL_FAMILIES, root / "ciel" / name / "versions"),
                                        ("git", GIT_REPOSITORIES, root / "git" / name)):
        if name in supported:
            result[provider] = sorted(path.name for path in folder.glob("*") if path.is_dir()
                                      and not path.is_symlink() and re.fullmatch(r"[0-9a-f]{40}", path.name))
    return result


def fetch_pdk(name: str, provider: str, revision: str) -> dict:
    """Download a specified build or source revision without changing active PDK aliases."""
    root = revision_root(name, provider, revision)
    if provider == "ciel":
        run_source("ciel", ("fetch", "--pdk-family", name, "--pdk-root", str(installation_root("PDK_ROOT")),
                            "--include-libraries", "all", revision), timeout=14400)
    else:
        if root.exists() or root.is_symlink():
            result = discover(name, provider, revision)
            if run_source("git", ("-C", str(root), "status", "--porcelain")):
                raise ValueError(f"installed Git PDK has local changes: {root}")
            return result
        root.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".flexsoc-pdk-", dir=root.parent) as temp:
            checkout = Path(temp) / "source"
            run_source("git", ("init", str(checkout)))
            run_source("git", ("-C", str(checkout), "fetch", "--depth=1", GIT_REPOSITORIES[name], revision))
            run_source("git", ("-C", str(checkout), "checkout", "--detach", "FETCH_HEAD"))
            if run_source("git", ("-C", str(checkout), "rev-parse", "HEAD")) != revision:
                raise ValueError("fetched Git revision differs from the requested commit")
            if root.exists() or root.is_symlink():
                raise ValueError(f"technology destination appeared during fetch: {root}")
            checkout.rename(root)
    result = discover(name, provider, revision)
    if provider == "ciel" and not result["counts"]["liberty"]:
        raise ValueError("Ciel returned without any discoverable Liberty views")
    return result
