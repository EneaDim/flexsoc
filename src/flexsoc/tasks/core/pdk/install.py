"""Explicitly fetch a fixed ORFS platform source bundle into a new installation."""
import re
import tempfile
from pathlib import Path

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.core.pdk.views import Technology, executable, installation_root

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
