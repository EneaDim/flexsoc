"""Read and render independent engineering report snapshots."""
from pathlib import Path

from flexsoc.reporting.core import write_report
from flexsoc.reporting.dashboard import dashboard
from flexsoc.reporting.asic import asic_review, syn_review
from flexsoc.reporting.assurance import crossing_review, formal_review
from flexsoc.reporting.structure import graph_review, lint_review, sdc_review
from flexsoc.reporting.verification import functional_review, model_review
from flexsoc.reporting.workloads import ppa_review, workload_review
from flexsoc.tasks.config.context import Workspace


def collect(stage: str, workspace: Path, project: Path, interface: str, abstraction: str = "post_syn",
            test: str = "smoke", exploration: Path | None = None) -> dict:
    """Dispatch one independent read-only report adapter."""
    if stage in ("power_analysis", "fusion"):
        return workload_review(stage, workspace, project, interface, abstraction, test)
    if stage == "ppa":
        if exploration is None:
            raise ValueError("ppa requires --exploration")
        return ppa_review(exploration, workspace, interface)
    if stage == "syn":
        return syn_review(workspace, project, interface)
    if stage in ("sta", "power_estimate"):
        return asic_review(stage, workspace, project, interface, abstraction)
    if stage == "model":
        return model_review(workspace)
    if stage == "functional":
        return functional_review(workspace, interface)
    if stage in ("cdc", "rdc"):
        return crossing_review(stage, workspace, project, interface)
    if stage == "formal":
        return formal_review(workspace, project, interface)
    return {"graph": graph_review, "lint": lint_review, "sdc": sdc_review}[stage](
        workspace, project, interface)


def generate_review(stage: str, workspace: Path, project: Path, interface: str, abstraction: str,
                    tests: tuple[str, ...], output: Path, exploration: Path | None = None) -> int:
    """Generate an independent snapshot without invoking native producers."""
    workspace, project, output = Workspace(workspace).root, Workspace(project).root, Workspace(output).root
    if (output.is_relative_to(workspace) or workspace.is_relative_to(output)
            or output.is_relative_to(project) or project.is_relative_to(output) or output.exists()):
        raise ValueError("output must be a new independent directory outside workspace and repository")
    if stage == "dashboard":
        return dashboard(output, workspace, project, interface, abstraction, tests, exploration, collect)
    if len(tests) != 1:
        raise ValueError("multiple --test values require dashboard")
    write_report(output, collect(stage, workspace, project, interface, abstraction, tests[0], exploration))
    return 0
