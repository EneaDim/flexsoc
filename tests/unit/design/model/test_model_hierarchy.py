"""Exercise recursive scenario identity and engineering dataset contracts."""
import json

import pytest

from flexsoc.tasks.dv.model.report import numerical_dataset
from flexsoc.tasks.dv.model.scenarios import ModelScenarios


def test_recursive_model_catalogue_is_static_and_unique(tmp_path):
    """Nested declarations are visible without importing or executing them."""
    root = tmp_path / "scenarios"
    for group in ("components", "system"):
        folder = root / group
        folder.mkdir(parents=True)
        (folder / "__init__.py").write_text('"""Package."""\n')
    first = root / "components/fir.py"
    first.write_text('SCENARIO = "fir"\nraise RuntimeError("never import")\n')
    (root / "system/helper.py").write_text('VALUE = 1\n')
    assert ModelScenarios.scenario_paths(root) == (first,)
    (root / "system/fir.py").write_text('SCENARIO = "fir"\n')
    with pytest.raises(ValueError, match="duplicate"):
        ModelScenarios.scenario_paths(root)


def test_plot_metadata_is_explicit_and_bounded(tmp_path):
    """Only sealed, well-shaped vectors with declared axes can become datasets."""
    meta = tmp_path / "plots.json"
    vectors = tmp_path / "vectors.csv"
    vectors.write_text("time,i,q\n0,1,-1\n1,2,-2\n")
    definition = {"schema": 1, "rows": 2, "case": "test", "plots": [
        {"kind": "scatter", "scale": "linear", "x": "i", "x_label": "I", "y_label": "Q",
         "title": "I/Q", "series": [{"column": "q", "label": "Symbols"}]}]}
    meta.write_text(json.dumps(definition))
    data, size = numerical_dataset(tmp_path, {meta, vectors}, 10000)
    assert data["rows"] == [[0.,1.,-1.], [1.,2.,-2.]] and size == vectors.stat().st_size
    with pytest.raises(ValueError, match="byte budget"):
        numerical_dataset(tmp_path, {meta, vectors}, 1)
    with pytest.raises(ValueError, match="not in verified"):
        numerical_dataset(tmp_path, {meta}, 10000)
    definition["plots"][0]["x"] = "missing"
    meta.write_text(json.dumps(definition))
    with pytest.raises(ValueError, match="unknown fields"):
        numerical_dataset(tmp_path, {meta, vectors}, 10000)
