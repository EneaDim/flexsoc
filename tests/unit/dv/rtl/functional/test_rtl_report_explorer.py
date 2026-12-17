"""Test report parsing using authored vector and trace examples, not fake executions."""
import json
import re

import pytest
from flexsoc.tasks.dv.rtl.functional.report import explorers, vector_records, recorded_rows, embedded_data


def test_exact_vectors_and_sealed_explorer(tmp_path):
    """Render exact multi-field records, matching trace time and only sealed artifacts."""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"vectors": {"out": {"fields": {"i": 16, "q": 64}, "format": "jsonl"}}}))
    paths = {config}
    for category, values in (("expected", {"i": 65535, "q": 2**64-1}),
                             ("actual", {"i": 65535, "q": 2**64-1}),
                             ("requested", {"i": 4, "q": 5})):
        folder = tmp_path / category
        folder.mkdir()
        path = folder / "out.jsonl"
        path.write_text(json.dumps(values) + "\n")
        if category != "requested":
            paths.add(path)
    trace = tmp_path / "control.jsonl"
    trace.write_text("\n".join(json.dumps(event) for event in [
        {"op": "output_observed", "interface": "out", "payload": {"i": 65535, "q": 2**64-1}, "time_ps": 42},
        {"op": "csr_write", "register": "</script><script>bad()</script>", "value": 4, "time_ps": 12}]) + "\n")
    html = explorers(tmp_path, paths | {trace})
    assert "Stream Explorer — out" in html and "CSR Explorer" in html
    assert "<script>bad()" not in html
    datasets = [json.loads(value) for value in re.findall(r'<script type="application/json">(.*?)</script>', html)]
    assert datasets[0]["records"] == {"expected": [["65535", str(2**64-1)]], "actual": [["65535", str(2**64-1)]]}
    assert datasets[0]["times"] == {"actual": ["42"]}
    assert datasets[1]["rows"][0]["register"] == "</script><script>bad()</script>"
    assert "CSR Explorer" not in explorers(tmp_path, paths)
    assert explorers(tmp_path, {trace}) and "Stream Explorer" not in explorers(tmp_path, {trace})


def test_vector_limits_and_invalid_data(tmp_path):
    """Accept scalar hex, flag a truncated prefix, and reject out-of-range values."""
    path = tmp_path / "sample.vec"
    path.write_text("ffff\n8000\n")
    assert vector_records(path, {"sample": 16}) == ([["65535"], ["32768"]], False)
    assert recorded_rows(path, 1, lambda line: int(line, 16)) == ([65535], True)
    with pytest.raises(ValueError, match="bit pattern"):
        vector_records(path, {"sample": 8})
    assert "\\u003c" in embedded_data({"x": "</script>"})


def test_measurements_are_grouped_from_sealed_control_events(tmp_path):
    """Show actual ranges and failures without manufacturing a simulator outcome."""
    trace = tmp_path / 'control.jsonl'
    trace.write_text('\n'.join(json.dumps({
        'op': 'measurement', 'name': '<latency_ps>', 'actual': actual,
        'minimum': 90, 'maximum': 100,
    }) for actual in (90, 100, 101)) + '\n')
    assert 'Measured acceptance criteria' not in explorers(tmp_path, set())
    html = explorers(tmp_path, {trace})
    assert 'Measured acceptance criteria' in html and '&lt;latency_ps&gt;' in html
    assert '90 .. 100' in html and '90 .. 101' in html
    assert '<td>3</td><td>1</td><td class="FAIL">FAIL</td>' in html


def test_mixed_numeric_and_exact_expected_ordinals(tmp_path):
    """Never align an exact-only expected subset with all observed transactions."""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"vectors": {"out": {"fields": {"data": 8}, "format": "hex"}}}))
    paths = {config}
    for category, name, content in (("expected", "out.vec", "02\n"),
                                    ("actual", "out.vec", "01\n02\n"),
                                    ("expected", "out.numeric.jsonl", '{"ordinal":0}\n')):
        folder = tmp_path / category
        folder.mkdir(exist_ok=True)
        path = folder / name
        path.write_text(content)
        paths.add(path)
    html = explorers(tmp_path, paths)
    assert "Numerical reference" in html
    dataset = json.loads(re.search(r'<script type="application/json">(.*?)</script>', html)[1])
    assert dataset["records"] == {"actual": [["1"], ["2"]]}
