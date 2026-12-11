"""Native ORFS configuration and physical checkpoint invocation."""
from pathlib import Path
import re

from flexsoc.tasks.syn.common import native
from flexsoc.tasks.core.pdk.views import Technology, executable
from flexsoc.templates.engine import templates


def physical_config(technology: Technology, top: str, netlist: Path, sdc: Path,
                    path: Path, settings: dict) -> Path:
    """Use the authored ORFS template and an explicit already mapped netlist."""
    text = templates.render("impl/orfs/config.mk.j2", top=top, platform=technology.platform,
        netlist=netlist, sdc_file=sdc,
        corners=tuple(technology.corners.items()) if len(technology.corners) > 1 else (),
        corner_names=" ".join(technology.corners),
        hold_slack_margin=settings["hold_slack_margin"], slew_margin=settings["slew_margin"],
        cap_margin=settings["cap_margin"], core_utilization=settings["core_utilization"],
        place_density=settings["place_density"], liberty=technology.repair_liberty)
    if path.exists() and path.read_text(encoding="utf-8") != text:
        raise ValueError(f"ORFS checkpoint configuration changed: {path}")
    if not path.exists():
        path.write_text(text, encoding="utf-8")
    return path


def execute_orfs(technology: Technology, config: Path, work: Path, log: Path,
                 target: str, jobs: int) -> None:
    """Run the selected native target with the pinned environment's tool executables."""
    overrides = []
    for line in config.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"\s*export\s+(\w+)\s*(?::=|=)\s*(.*?)\s*", line)
        if match:
            overrides.append(f"{match[1]}={match[2]}")
    native([executable("make"), "-C", technology.makefile.parent, "--no-print-directory",
            f"DESIGN_CONFIG={config}", f"WORK_HOME={work}", "FLOW_VARIANT=base",
            f"OPENROAD_EXE={executable('openroad')}", f"YOSYS_EXE={executable('yosys')}",
            f"NUM_CORES={jobs}", *overrides, target], work, log)


DEFAULT_PHYSICAL = {"core_utilization": 50, "place_density": 0.58,
                    "hold_slack_margin": 0.05, "slew_margin": 30, "cap_margin": 30, "jobs": 2}
