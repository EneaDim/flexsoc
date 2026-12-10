"""Present SoC results without inspecting or writing workspace files."""
from __future__ import annotations

import json

from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.design.soc.soc import SocResult


class SocRenderer:
    """Render compact and detailed views using the shared terminal language."""

    def render(self, result: SocResult, view: str, as_json: bool) -> str:
        """Serialize real operation and Evidence dimensions independently."""
        if as_json:
            return json.dumps(result.as_dict(), indent=2, sort_keys=True)
        rows = [("Operation", result.status), ("Run", result.run_dir),
                ("Import state", result.imported.state), ("Import freshness", result.imported.freshness),
                ("Import integrity", result.imported.integrity), ("Import selection", result.import_applicability),
                ("Composition state", result.accepted.state),
                ("Composition freshness", result.accepted.freshness), ("Composition integrity", result.accepted.integrity),
                ("RTL generation", "GENERATED" if result.generated.state == "RECORDED" else "NOT_RUN"),
                ("Generation freshness", result.generated.freshness), ("Generation integrity", result.generated.integrity), ("SoC qualification", "NOT_RUN")]
        if result.imports is not None:
            for name, instance in result.imports["instances"].items():
                rows.append((name, instance["scope"]) if instance["scope"] != "SCOPE_GAP"
                            else (f"{name} (SCOPE_GAP)", "PARTIAL"))
                if view == "show":
                    rows.append((f"{name} release", instance["release"]))
                    rows.extend((f"{name} limitation", item) for item in instance["limitations"])
            rows.append(("Source root", result.run_dir / "design/rtl/dependencies"))
            rows.append(("Imported RTL sources", len(result.imports["sources"])))
            rows.append(("Imported files", len(result.imports["files"])))
        if view == "show":
            rows.extend(("Path", path) for path in result.files)
            rows.extend((("Import Evidence", result.imported.record), ("Composition Evidence", result.accepted.record),
                         ("Generation Evidence", result.generated.record)))
            if result.imports:
                rows.extend(("Source", path) for path in result.imports["sources"])
        return render_table("FlexSoC SoC", ("Field", "Value"), rows)
