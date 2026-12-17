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


def test_export_exact_bytes_for_large_payload(tmp_path):
    data = report("probe", "Example", {"rows": [{"n": i, "s": "<>&"} for i in range(1000)]}, [])
    expected_html = render(data).encode()
    expected_json = (json.dumps(data, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode()
    write_report(tmp_path / "review", data)
    assert (tmp_path / "review/index.html").read_bytes() == expected_html
    assert (tmp_path / "review/report.json").read_bytes() == expected_json


@pytest.mark.parametrize("view,values", [
    ("review", {"payload": "{}"}),
    ("model", {"payload": "{}"}),
    ("rtl", {"top": "<unsafe>", "snapshot": "snapshot", "heading": "", "counts": {},
             "rows": "", "sections": "", "sources": ""}),
    ("synthesis", {"report_json": "{}"}),
])
def test_specialist_reports_share_the_offline_shell(view, values):
    """All explorers have one identity, one theme control and the same base assets."""
    from flexsoc.templates.engine import templates

    html = templates.render(f"reporting/{view}/index.html.j2", **values)
    assert html.count('class="report-header"') == 1
    assert html.count('id="theme"') == 1
    assert html.count("function bindReviewTheme") == 1
    assert html.count("--orange: #ff9b3d") == 1
    assert 'src="https://' not in html and 'href="https://' not in html
    if view == "rtl":
        assert "&lt;unsafe&gt;" in html and "<unsafe>" not in html
