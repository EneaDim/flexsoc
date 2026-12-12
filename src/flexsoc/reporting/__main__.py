"""Explicit offline report generation from existing FlexSoC stage results."""
import argparse
from pathlib import Path

from flexsoc.reporting.service import generate_review
from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.design.rtl.interfaces import RTL_INTERFACES


def main(argv: list[str] | None = None) -> int:
    """Render an explicit report to a new independent output directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("dashboard", "model", "functional", "graph", "lint", "sdc", "cdc", "rdc", "formal", "syn", "sta", "power_estimate", "power_analysis", "fusion", "ppa"))
    parser.add_argument("--workspace", type=Path, help="Workspace; defaults to FLEXSOC_WS.")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--itf", choices=RTL_INTERFACES, default="reg_iface")
    parser.add_argument("--abstraction", choices=("post_syn", "post_impl"), default="post_syn")
    parser.add_argument("--test", action="append", help="Workload Scenario; repeat for dashboard. Default: smoke.")
    parser.add_argument("--exploration", type=Path, help="Existing PPA exploration directory or report.json.")
    parser.add_argument("--output", type=Path, required=True, help="New directory outside the workspace and repository.")
    args = parser.parse_args(argv)
    try:
        workspace = Workspace(args.workspace).root
        code = generate_review(args.stage, workspace, args.project_root, args.itf, args.abstraction,
                               tuple(args.test or ["smoke"]), args.output, args.exploration)
        print(args.output.resolve() / "index.html")
        return code
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        parser.exit(1, f"Report unavailable: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
