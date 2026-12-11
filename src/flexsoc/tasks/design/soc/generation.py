"""Generate one selected fabric into a caller-owned staging directory."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from flexsoc.executors.process import ExecutionContext
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.soc.composition import Composition, safe_path
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.design.soc.interconnect import axi_gen, reg_iface_gen, tlul_gen
from flexsoc.tasks.vendor.vendor import verify_snapshot


class FabricGenerator:
    """Select the native or rendered fabric and retain actual producer provenance."""

    def __init__(self, run_dir: Path, project: Path, topology: Topology, settings: dict):
        """Bind one accepted topology and its authored configuration."""
        self.run_dir = run_dir
        self.project = project
        self.topology = topology
        self.settings = settings
        self.generator = {"tlul": tlul_gen, "reg_iface": reg_iface_gen,
                          "axi_lite": axi_gen, "axi": axi_gen}[topology.protocol]

    def render_top(self, composition: Composition, ports: dict, images: dict) -> str:
        """Render the integration boundary using the selected fabric backend."""
        return self.generator.render_top(composition, self.topology, self.settings, ports, images)

    def generate(self, stage: Path, staged_metadata: Path, logs: Path) -> tuple[tuple[str, ...], dict, Path]:
        """Generate crossbar sources and return the actual log and provenance."""
        project, topology, settings = self.project, self.topology, self.settings
        interface, generator = topology.protocol, self.generator
        xbar = stage / "xbar"
        if interface == "tlul":
            verify_snapshot(project, "opentitan_tlgen")
            tool = safe_path(project / "vendor/opentitan_tlgen/util/tlgen.py")
            reggen = safe_path(project / "vendor/opentitan_reggen/util")
            if not (reggen / "reggen/validate.py").is_file():
                raise FileNotFoundError("pinned RegGen validation module unavailable")
            if not tool.is_file():
                raise FileNotFoundError(f"native TLGen unavailable: {tool}")
            config = staged_metadata / "tlgen.hjson"
            config.write_text(json.dumps(tlul_gen.native_config(topology, settings), indent=2) + "\n", encoding="utf-8")
            native = stage / "native"
            native.mkdir()
            command = [sys.executable, str(tool), "--topcfg", str(config), "--outdir", str(native)]
            with tempfile.NamedTemporaryFile(prefix="tlgen-", suffix=".log", dir=logs, mode="w",
                                             encoding="utf-8", delete=False) as log:
                log.write(f"$ {' '.join(command)}\n")
                try:
                    completed = ExecutionContext.current().processes.run(command, cwd=project, timeout=120, capture_output=True,
                                            text=True, check=False, env={**os.environ, "PYTHONPATH": str(reggen),
                                                "PYTHONDONTWRITEBYTECODE": "1"})
                    log.write(f"exit={completed.returncode}\n{completed.stdout}\n{completed.stderr}\n")
                except (OSError, subprocess.TimeoutExpired) as exc:
                    log.write(f"FAILED: {exc}\n")
                    raise RuntimeError(f"TLGen failed; see {log.name}: {exc}") from exc
            if completed.returncode:
                raise RuntimeError(f"TLGen exit {completed.returncode}; see {log.name}")
            generated_names = (f"tl_{topology.name}_pkg.sv", f"xbar_{topology.name}.sv")
            for name in generated_names:
                source = native / "rtl/autogen" / name
                if not source.is_file() or source.stat().st_size == 0:
                    raise RuntimeError(f"TLGen did not generate {name}; see {log.name}")
                shutil.copyfile(source, xbar / name)
            # Native configuration and source identity are retained, but upstream
            # DV collateral is not system verification and is not compiled.
            tool_sources = [tool, *sorted((tool.parent / "tlgen").glob("*.py")),
                            *sorted((tool.parent / "tlgen").glob("*.tpl")), reggen / "reggen/validate.py", reggen / "reggen/__init__.py",
                            project / "vendor/opentitan_tlgen.lock.json",
                            project / "vendor/opentitan_reggen.lock.hjson",
                            project / "src/flexsoc/tasks/design/soc/interconnect/tlul_gen.py",
                            project / "src/flexsoc/tasks/design/soc/interconnect/bindings.py",
                            project / "src/flexsoc/templates/design/soc/soc.sv.j2",
                            *sorted((project / "src/flexsoc/templates/design/soc/interconnect/tlul").glob("*.j2"))]
            provenance = {"generator": "OpenTitan TLGen", "python": sys.version.split()[0],
                          "hjson": version("hjson"), "mako": version("mako"),
                          "log": Path(log.name).relative_to(self.run_dir).as_posix(),
                          "sources": {str(p.relative_to(project)): EvidenceStore.sha256(safe_path(p)) for p in tool_sources}}
        else:
            # In-process rendering has no external tool exit code. Record the
            # actual render attempt and source identity, not a simulator result.
            with tempfile.NamedTemporaryFile(prefix=f"{interface.replace('_', '-')}-gen-", suffix=".log", dir=logs,
                                             mode="w", encoding="utf-8", delete=False) as log:
                try:
                    generated = generator.render_crossbar(topology, settings)
                    generated_names = tuple(generated)
                    for name, text in generated.items():
                        (xbar / name).write_text(text, encoding="utf-8")
                    log.write(f"Rendered {interface} RTL: " + ", ".join(generated_names) + "\n")
                except Exception as exc:
                    log.write(f"FAILED: {exc}\n")
                    raise
            tool_sources = [project / f"src/flexsoc/tasks/design/soc/interconnect/{generator.__name__.rsplit('.', 1)[-1]}.py",
                            *sorted((project / "src/flexsoc/templates/design/soc/interconnect" / interface).glob("*.j2")),
                            project / "src/flexsoc/tasks/design/soc/interconnect/bindings.py",
                            project / "src/flexsoc/templates/design/soc/soc.sv.j2"]
            provenance = {"generator": f"FlexSoC {generator.__name__.rsplit('.', 1)[-1]}", "python": sys.version.split()[0],
                          "jinja2": version("jinja2"), "log": Path(log.name).relative_to(self.run_dir).as_posix(),
                          "sources": {str(p.relative_to(project)): EvidenceStore.sha256(safe_path(p)) for p in tool_sources}}
        owner = project / "src/flexsoc/tasks/design/soc/generation.py"
        provenance["sources"][owner.relative_to(project).as_posix()] = EvidenceStore.sha256(safe_path(owner))
        return generated_names, provenance, Path(log.name)
