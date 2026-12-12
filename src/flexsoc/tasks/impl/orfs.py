"""Native ORFS configuration and physical checkpoint invocation."""
from pathlib import Path
import re

from flexsoc.tasks.core.asic import native, number
from flexsoc.tasks.core.pdk.views import Technology, executable
from flexsoc.templates.engine import templates


def physical_config(technology: Technology, top: str, netlist: Path, sdc: Path,
                    path: Path, settings: dict) -> Path:
    """Use the authored ORFS template and an explicit already mapped netlist."""
    adjustment = settings.get("routing_layer_adjustment")
    route_hook = path.with_name("pre_global_route.tcl")
    if adjustment is not None:
        number(adjustment, "routing_layer_adjustment", 0, 0.95)
        hook = templates.render("impl/orfs/pre_global_route.tcl.j2", adjustment=adjustment)
        if route_hook.exists() and route_hook.read_text(encoding="utf-8") != hook:
            raise ValueError(f"ORFS routing hook changed: {route_hook}")
        if not route_hook.exists():
            route_hook.write_text(hook, encoding="utf-8")
    text = templates.render("impl/orfs/config.mk.j2", top=top, platform=technology.platform,
        netlist=netlist, sdc_file=sdc,
        corners=tuple(technology.corners.items()) if len(technology.corners) > 1 else (),
        corner_names=" ".join(technology.corners),
        hold_slack_margin=settings["hold_slack_margin"], slew_margin=settings["slew_margin"],
        cap_margin=settings["cap_margin"], core_utilization=settings["core_utilization"],
        place_density=settings["place_density"], liberty=technology.repair_liberty,
        density_addon=settings.get("place_density_lb_addon", 0.20),
        routing_hook=route_hook if adjustment is not None else None,
        routing_iterations=settings.get("routing_iterations"),
        global_padding=settings.get("global_padding", 0), detail_padding=settings.get("detail_padding", 0),
        setup_slack_margin=settings.get("setup_slack_margin", 0),
        cts_cluster_size=settings.get("cts_cluster_size", 8))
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
            f"NUM_CORES={jobs}", *overrides, target], work, log,
           phase="Floorplan preparation" if target == "2_1_floorplan" else "Physical implementation")


# Preserve the legacy schema when reading existing authored workspaces.
LEGACY_PHYSICAL = {"core_utilization": 50, "place_density": 0.58,
                   "hold_slack_margin": 0.05, "slew_margin": 30, "cap_margin": 30, "jobs": 2}
DEFAULT_PHYSICAL = {**LEGACY_PHYSICAL, "core_utilization": 40,
                    "place_density_lb_addon": None, "routing_layer_adjustment": None,
                    "routing_iterations": None, "global_padding": 0, "detail_padding": 0,
                    "setup_slack_margin": 0, "cts_cluster_size": None}
