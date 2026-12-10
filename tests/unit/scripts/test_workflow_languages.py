"""Exercise automatic selection of authored model/test entrypoint pairs."""
import json

import pytest
from scripts import run_ip_flow as run


def test_reference_languages():
    """Detect the actual reference fixture source sets, not installed executables."""
    assert run.fixture_languages("single") == ("python", "c", "octave")
    assert run.fixture_languages("multi") == ("python", "c", "octave")
    assert run.fixture_languages("ethernet") == ("python",)
    assert run.fixture_languages("ethernet", ("python", "c", "octave")) == ("python",)
    assert run.fixture_languages("single", ("python", "c")) == ("python", "c")
    with pytest.raises(ValueError, match="no selected authored"):
        run.fixture_languages("ethernet", ("c",))


def test_incomplete_authored_language(tmp_path, monkeypatch):
    """A half-authored pair is an error, even when filtered out."""
    monkeypatch.setattr(run, "FIXTURES", tmp_path)
    root = tmp_path / "custom"
    for folder in ("config", "design/model", "dv/model"):
        (root / folder).mkdir(parents=True)
    (root / "config/settings.json").write_text(json.dumps({"name": "custom"}))
    (root / "design/model/custom_model.py").write_text("# Model\n")
    (root / "dv/model/custom_model_tests.py").write_text("# Tests\n")
    (root / "design/model/custom_model.c").write_text("/* Model */\n")
    with pytest.raises(ValueError, match="incomplete authored c"):
        run.fixture_languages("custom", ("python",))


def test_fixture_copy_preserves_mixed_dependencies_and_documents(tmp_path, monkeypatch):
    """Selecting a runner must not discard shared helpers or opaque data."""
    fixtures = tmp_path / "fixtures"
    monkeypatch.setattr(run, "FIXTURES", fixtures)
    root = fixtures / "custom"
    files = {
        "config/settings.json": b'{"name": "custom"}',
        "spec/cds/product.pdf": b"%PDF-1.7\x00custom\xff",
        "design/model/custom_model.py": b"# custom\n",
        "design/model/custom_model.c": b"/* custom */\n",
        "design/model/data/coeff.mat": b"\x00custom\xff",
        "dv/model/custom_model_tests.py": b"# custom tests\n",
        "dv/model/custom_model_tests.c": b"/* custom tests */\n",
        "dv/model/Makefile": b"# custom build\n",
        "dv/model/helpers/native.c": b"/* custom helper */\n",
        "dv/model/data/vectors.dat": b"\x00custom\xff",
        "dv/model/results/summary.json": b"{}",
    }
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    dest = tmp_path / "run"
    run.seed_fixture(dest, "custom", "spec", "design/model", "dv/model",
                     name="renamed", languages=("python",))
    for name in ("spec/cds/product.pdf", "design/model/data/coeff.mat", "dv/model/data/vectors.dat"):
        assert (dest / name).read_bytes() == files[name]
    assert (dest / "design/model/renamed_model.c").read_bytes() == b"/* renamed */\n"
    assert (dest / "dv/model/helpers/native.c").read_bytes() == b"/* renamed helper */\n"
    assert (dest / "dv/model/Makefile").read_bytes() == b"# renamed build\n"
    assert (dest / "dv/model/renamed_model_tests.py").is_file()
    assert not (dest / "dv/model/renamed_model_tests.c").exists()
    assert not (dest / "dv/model/results").exists()
