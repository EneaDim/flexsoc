"""Read and validate the authored CSR bank inventory."""
from __future__ import annotations

import json
import re
from pathlib import Path

from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.evidence.sources import csr_files


class RegisterBanks:
    """Own bank identity, source inventory and pre-RegGen structural checks."""

    def __init__(self, run_dir: Path):
        """Bind the authored bank inventory to a workspace."""
        self.run_dir = run_dir
        self.directory = run_dir / "design" / "rtl" / "csr"

    def name(self) -> str:
        """Read the validated design name from the current run's Config."""
        path = Workspace(self.run_dir).metadata / "settings.json"
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(f"run configuration not found: {path}")
        name = json.loads(path.read_text(encoding="utf-8")).get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError(f"invalid IP name in Config: {name!r}")
        return name

    def expected(self) -> tuple[Path, ...]:
        """Use configured bank names, or one default bank for authoring."""
        settings = EvidenceStore.read_json(Workspace(self.run_dir).metadata / "settings.json")
        banks = settings.get("csr_banks")
        names = [item["block"] for item in banks.values()] if banks is not None else [self.name()]
        if any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) for name in names):
            raise ValueError("invalid CSR block name")
        return tuple(self.directory / f"{name}.hjson" for name in names)

    def check_banks(self) -> None:
        """Reject an explicit binding that disagrees with authored register maps."""
        settings = EvidenceStore.read_json(Workspace(self.run_dir).metadata / "settings.json")
        if "csr_banks" in settings and set(self.sources()) != set(self.expected()):
            raise ValueError("configured CSR banks disagree with authored HJSON")

    def sources(self) -> tuple[Path, ...]:
        """Read authored HJSON banks through the shared safe inventory."""
        return csr_files(self.directory)

    def validate_sources(self, sources: tuple[Path, ...]) -> tuple[int, ...]:
        """Check HJSON syntax, identity and basic structure; RegGen owns semantics."""
        import hjson

        widths = []
        for path in sources:
            try:
                block = hjson.loads(path.read_text(encoding="utf-8"),
                                    object_pairs_hook=EvidenceStore.unique_object)
                if not isinstance(block, dict) or block.get("name") != path.stem:
                    raise ValueError("register block name must match the HJSON filename")
                if not isinstance(block.get("registers"), (list, dict)):
                    raise ValueError("registers must be a list or bank mapping")
                width = int(str(block.get("regwidth", "32")), 0)
                if width <= 0:
                    raise ValueError("regwidth must be positive")
            except (ValueError, TypeError, UnicodeError) as exc:
                raise ValueError(f"{path.name}: {exc}") from exc
            widths.append(width)
        return tuple(widths)

    def inputs(self) -> dict[str, Path]:
        """Supply run-relative HJSON filenames to Evidence."""
        return {p.relative_to(self.run_dir).as_posix(): p for p in self.sources()}
