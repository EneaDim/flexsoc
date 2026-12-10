"""Discover authored Model Tests without importing user scenarios."""
from __future__ import annotations

import ast
import re
from pathlib import Path

from flexsoc.tasks.core.evidence.sources import model_files

LANGUAGES = {"python": "py", "c": "c", "octave": "m"}


class ModelScenarios:
    """Catalogue a model test tree and its language entry points."""

    def __init__(self, directory: Path, model_dir: Path, name: str):
        """Retain the authored source root and entry point identity."""
        self.directory = directory
        self.model_dir = model_dir
        self.name = name

    def groups(self) -> dict[str, Path]:
        """Discover existing entry points; helper layout is entirely authored."""
        groups = {}
        for language, suffix in LANGUAGES.items():
            test = self.directory / f"{self.name}_model_tests.{suffix}"
            if test.exists() or test.is_symlink():
                self.check_paths((test,))
                if not test.is_file():
                    raise ValueError(f"invalid Model Tests entry point: {test}")
                groups[language] = test
        return groups

    def check_paths(self, files: tuple[Path, ...]) -> None:
        """Reject symlinks and unsafe stage directories before writing or hashing."""
        if (self.directory.is_symlink() or self.directory.parent.is_symlink()
                or self.model_dir.is_symlink() or self.model_dir.parent.is_symlink()
                or any(path.is_symlink() for path in files)):
            raise ValueError("unsafe Model Tests path")

    @staticmethod
    def is_model_scenario(path: Path) -> bool:
        """Discover static model scenario declarations without importing authored code."""
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"unsafe Model scenario module: {path}")
        if path.name.startswith("_"):
            return False
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        names = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        assignments = {target.id for node in tree.body if isinstance(node, ast.Assign)
                       for target in node.targets if isinstance(target, ast.Name)}
        assignments.update(node.target.id for node in tree.body
                           if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name))
        return bool({"CASES", "SCENARIO"} & assignments or {"inputs", "expected"} <= names)

    @classmethod
    def scenario_paths(cls, directory: Path) -> tuple[Path, ...]:
        """Find static Python scenario declarations recursively with unique leaf IDs."""
        paths = tuple(path for path in model_files(directory, ("python",))
                      if path.suffix == ".py" and cls.is_model_scenario(path))
        if len({path.stem for path in paths}) != len(paths):
            raise ValueError("duplicate Python Model scenario names")
        return paths

    def declared_cases(self) -> tuple[str, ...]:
        """Read scenario IDs from known scaffold syntax without executing authored code."""
        discovered: dict[str, list[str]] = {}
        groups = self.groups()
        for language in groups:
            names: list[str] = []
            try:
                if language == "python":
                    names = [p.stem for p in self.scenario_paths(self.directory / "scenarios")]
                else:
                    path = self.directory / ("scenarios.h" if language == "c" else "scenarios.m")
                    if not path.is_file():
                        continue
                    source = path.read_text(encoding="utf-8")
                    if language == "c":
                        match = re.search(r"SCENARIOS\s*\[\s*\]\s*=\s*\{(.*?)\}", source, re.S)
                        if match:
                            names = re.findall(r'"([A-Za-z_]\w*)"', match.group(1))
                    else:
                        match = re.search(r"cases\s*=\s*\{(.*?)\}", source, re.S)
                        if match:
                            names = re.findall(r"'([A-Za-z_]\w*)'", match.group(1))
            except (OSError, SyntaxError, ValueError):
                # Static hints are not a prerequisite for native execution.
                continue
            if names and len(names) == len(set(names)):
                discovered[language] = names
        multiple = len(groups) > 1
        return tuple(f"{language}:{name}" if multiple else name
                     for language, names in discovered.items() for name in names)
