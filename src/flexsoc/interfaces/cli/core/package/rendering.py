"""Read-only presentation of package save and load outcomes."""
from __future__ import annotations
import json
from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.core.package.package import PackageResult


class PackageRenderer:
    """Render one package transfer result without filesystem operations."""

    def render(self, result: PackageResult, as_json: bool) -> str:
        """Format the saved library path or loaded workspace."""
        data = {"status": result.status, "path": str(result.path), "name": result.name,
                "version": result.version, "level": result.level,
                "interfaces": list(result.interfaces), "qualification": result.qualification}
        if result.workload is not None:
            data["workload"] = result.workload
        return json.dumps(data, indent=2) if as_json else render_table("FlexSoC Package", ("Field", "Value"), data.items())
