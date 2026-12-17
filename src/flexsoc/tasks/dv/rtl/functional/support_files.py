"""Generate and validate the workspace-owned verification support templates."""

import ast
from pathlib import Path

from flexsoc.tasks.core.evidence.sources import authored_files
from flexsoc.templates.engine import templates


# Static Python templates need no DUT substitutions. The entry points and
# wrapper use Jinja templates to bind the actual configured interfaces.
_TEMPLATE_ROOT = "dv/rtl/functional/support"
_MODULES = (
    "__init__.py", "drivers.py", "export.py", "runtime.py",
    "scenario.py", "scoreboard.py",
)


def prepare_support(functional: Path) -> bool:
    """Render the local support once, preserving existing authored files."""
    target = functional / "support"
    if target.exists() or target.is_symlink():
        require_support(functional)
        return False
    # Render before writing so a missing or invalid template cannot leave a
    # partially generated package behind.
    sources = {name: templates.render(f"{_TEMPLATE_ROOT}/{name}") for name in _MODULES}
    for name, source in sources.items():
        ast.parse(source, filename=name)
    target.mkdir(parents=True)
    for name, source in sources.items():
        (target / name).write_text(source, encoding="utf-8")
    return True


def require_support(functional: Path) -> tuple[Path, ...]:
    """Require the complete local package and parse its actual Python sources."""
    target = functional / "support"
    files = authored_files(target, None)
    if not {target / name for name in _MODULES} <= set(files):
        raise ValueError("incomplete local verification support; restore or migrate it explicitly")
    for path in files:
        if path.suffix == ".py":
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return files
