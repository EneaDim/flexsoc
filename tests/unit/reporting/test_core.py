"""Exercise the shared offline report contract without inventing EDA results."""
import json

import pytest
from flexsoc.reporting.core import embedded_json, render, report, table, tree, write_report


def test_render_and_export_preserve_independent_states(tmp_path):
    """Embed exact values safely and preserve stale failure status in the export."""
    result = {"status": "FAIL", "freshness": "STALE", "integrity": "VERIFIED",
              "reason": "</script><script>bad()</script>"}
    data = report("probe", "Example", result, [table("Rows", [{"value": -1}]),
                  tree("Details", result)])
    write_report(tmp_path / "review", data)
    html = (tmp_path / "review/index.html").read_text()
    payload = html.split('id="review-data">', 1)[1].split('</script>', 1)[0]
    assert json.loads(payload) == data
    assert json.loads((tmp_path / "review/report.json").read_text()) == data
    assert '<script>bad()' not in html
    assert data["states"] == {"status": "FAIL", "freshness": "STALE", "integrity": "VERIFIED"}
    with pytest.raises(FileExistsError):
        write_report(tmp_path / "review", data)


def test_invalid_payload_and_unsafe_destination(tmp_path):
    """Reject nonfinite values, unsupported schema and symlink destinations."""
    with pytest.raises(ValueError):
        embedded_json({"x": float("nan")})
    with pytest.raises(ValueError):
        render({"schema": "unknown"})
    (tmp_path / "alias").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="unsafe"):
        write_report(tmp_path / "alias/new", report("x", "x", {}, []))
    assert not (tmp_path / "new").exists()
