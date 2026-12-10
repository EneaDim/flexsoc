"""Render the result of a vendor import."""

import json
from dataclasses import asdict

from flexsoc.interfaces.cli.output import render_table
from flexsoc.tasks.vendor.vendor import VendorResult


class VendorRenderer:
    """Format importer diagnostics without interpreting vendor manifests."""

    def render(self, result: VendorResult, as_json: bool) -> str:
        """Present the already completed import."""
        if as_json:
            data = asdict(result)
            data["target"] = str(data["target"])
            return json.dumps(data, indent=2)
        status = "OK" if result.returncode == 0 else "FAIL"
        report = render_table("FlexSoC Vendor", ("Field", "Value"),
                              (("Name", result.name), ("Status", status),
                               ("Target", result.target), ("Exit code", result.returncode)))
        return report + ("\n" + result.output if result.output else "")
