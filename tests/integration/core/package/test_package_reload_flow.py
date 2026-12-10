"""Exercise a qualified L1 release through save, load, edit and requalification."""
from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
from scripts.run_ip_flow import seed_fixture

import json



def invoke(*args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(*args)


def test_save_load_edit_validate_run_and_requalify(tmp_path, monkeypatch):
    """Save L1, load another run, edit its model and qualify the new revision."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    original = tmp_path / "runs" / "original"
    imported = tmp_path / "runs" / "imported"
    library = tmp_path / "hw" / "ips"

    monkeypatch.setenv("FLEXSOC_WS", str(original))
    seed_fixture(original, "single", "spec", "design/model", "dv/model")
    for args in (
        ("config", "--init", "--ws", original, "--name", "demo", "--version", "1.0.0"),
        ("config", "--validate"),
        ("spec", "--validate"),
        ("model", "--validate"),
        ("mtest", "--validate"),
        ("mtest", "--run"),
        ("trace", "--run"),
        ("qualify", "--level", "L1", "--run"),
        ("package", "--save", "--library", library),
    ):
        code, stdout, stderr = invoke(*args)
        assert code == 0, (args, stdout, stderr)

    release = library / "demo" / "1.0.0"
    assert (release / ".flexsoc/manifest.json").is_file()
    assert (release / ".flexsoc/qualification/L1/qualification.json").is_file()
    assert not (release / "L1").exists()

    code, stdout, stderr = invoke("package", "--load", release, "--ws", imported)
    assert code == 0, (stdout, stderr)
    assert json.loads(invoke("config", "--summary", "--json")[1])["run_dir"] == str(original)
    monkeypatch.setenv("FLEXSOC_WS", str(imported))
    assert json.loads(invoke("config", "--summary", "--json")[1])["run_dir"] == str(imported)
    assert json.loads(invoke("mtest", "--show", "--json")[1])["status"] == "PASS"
    assert invoke("qualify", "--show")[0] == 0

    model = imported / "design/model/demo_model.py"
    model.write_text(model.read_text(encoding="utf-8") + "\n# Edited after loading.\n", encoding="utf-8")
    code, output, error = invoke("qualify", "--show")
    assert code == 0, error
    assert "STALE" in output and "qualified source snapshot" in output
    report = imported / ".flexsoc/qualification/L1/qualification.json"
    seal = imported / ".flexsoc/qualification/L1/qualification.sha256"
    before = (report.read_bytes(), seal.read_bytes(), report.stat().st_mtime_ns, seal.stat().st_mtime_ns)
    code, output, error = invoke("qualify", "--show", "--json")
    assert code == 0, error
    decision = json.loads(output)
    assert decision["status"] == "STALE"
    assert decision["checks"]["Current snapshot"] == "STALE"
    assert (report.read_bytes(), seal.read_bytes(), report.stat().st_mtime_ns, seal.stat().st_mtime_ns) == before
    assert json.loads(invoke("model", "--summary", "--json")[1])["freshness"] == "STALE"

    for args in (
        ("model", "--validate"),
        ("mtest", "--validate"),
        ("mtest", "--run"),
        ("trace", "--run"),
        ("qualify", "--level", "L1", "--run"),
    ):
        code, stdout, stderr = invoke(*args)
        assert code == 0, (args, stdout, stderr)

    assert json.loads(invoke("mtest", "--show", "--json")[1])["status"] == "PASS"
    assert json.loads(invoke("model", "--summary", "--json")[1])["freshness"] == "CLEAN"
    assert invoke("qualify", "--show")[0] == 0
    # A newly qualified imported revision may be saved to a different library.
    another_library = tmp_path / "other-library"
    code, stdout, stderr = invoke("package", "--save", "--library", another_library)
    assert code == 0, (stdout, stderr)
    assert (another_library / "demo/1.0.0/.flexsoc/manifest.json").is_file()
    # Saving the same name/version again requires explicit replacement.
    assert invoke("package", "--save", "--library", another_library)[0] != 0


def test_l1_qualification_ignores_independent_rtl_evidence(tmp_path, monkeypatch):
    """Keep an L1 release valid when an independent RTL Core is accepted."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "runs" / "demo"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    seed_fixture(run, "single", "spec", "design/model", "dv/model")
    for args in (
        ("config", "--init", "--ws", run, "--name", "demo", "--version", "1.0.0"),
        ("config", "--validate"),
        ("spec", "--validate"),
        ("model", "--validate"),
        ("mtest", "--validate"), ("mtest", "--run"),
        ("trace", "--run"), ("qualify", "--level", "L1", "--run"),
    ):
        code, stdout, stderr = invoke(*args)
        assert code == 0, (args, stdout, stderr)

    before = json.loads(invoke("qualify", "--show", "--json")[1])
    assert before["status"] == "QUALIFIED"
    for args in (("rtl", "--setup"),
                 ("rtl", "--validate")):
        code, stdout, stderr = invoke(*args)
        assert code == 0, (args, stdout, stderr)
    after = json.loads(invoke("qualify", "--show", "--json")[1])
    assert after["status"] == "QUALIFIED"
    assert invoke("package", "--save", "--library", tmp_path / "hw/ips")[0] == 0
    release = tmp_path / "hw/ips/demo/1.0.0"
    assert not any(name.startswith("design/rtl/") for name in
                   json.loads((release / ".flexsoc/manifest.json").read_text())["files"])


def test_public_compact_and_load_historical_release(tmp_path, monkeypatch):
    """Use the real CLI and archived L2 bytes without inheriting unrelated workspace preferences."""
    from flexsoc.tasks.core.package.release import Release, PAYLOAD
    from flexsoc.tasks.core.evidence.store import EvidenceStore

    repository = TEST_REPOSITORY
    source = repository / "hw/ips/gpio/1.0.0"
    original = Release(source)
    if original.manifest["schema"] == 3:
        # Exercise conversion from a directory even after the library has been compacted.
        source = tmp_path / "legacy/gpio/1.0.0"
        original.materialize(source)
        metadata = {k: v for k, v in original.manifest.items() if k != "storage"}
        metadata["schema"] = 2
        (source / ".flexsoc/manifest.json").write_text(json.dumps(metadata))
        original = Release(source)
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    run = tmp_path / "other-run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    for args in (("config", "--init", "--name", "other"),
                 ("config", "--validate"),
                 ("config", "--itf", "axi", "--level", "L1")):
        code, stdout, stderr = invoke(*args)
        assert code == 0, (args, stdout, stderr)
    prefs = run / ".flexsoc/cli_settings.json"
    before = prefs.read_bytes()
    library = tmp_path / "compact"
    for args in (("package", "--compact", source),
                 ("package", "--compact", source, "--library", library, "--force"),
                 ("package", "--compact", source, "--library", library, "--ws", run)):
        assert invoke(*args)[0] == 2
    assert not library.exists()
    code, stdout, stderr = invoke("package", "--compact", source, "--library", library, "--json")
    assert code == 0, (stdout, stderr)
    assert json.loads(stdout)["status"] == "COMPACTED"
    compact = Release(library / "gpio/1.0.0")
    assert compact.manifest["files"] == original.manifest["files"]
    assert compact.manifest["external_files"] == original.manifest["external_files"]
    assert (compact.directory / PAYLOAD).is_file()
    assert Release(source).manifest_bytes == original.manifest_bytes
    restored = tmp_path / "restored"
    code, stdout, stderr = invoke("package", "--load", compact.directory, "--ws", restored, "--json")
    assert code == 0, (stdout, stderr)
    result = json.loads(stdout)
    assert result["status"] == "LOADED" and result["level"] == "L2"
    assert result["qualification"] in ("QUALIFIED", "HISTORICAL")
    assert not (restored / PAYLOAD).exists()
    assert {path.relative_to(restored).as_posix(): EvidenceStore.sha256(path)
            for path in restored.rglob("*") if path.is_file() and
            path.relative_to(restored).as_posix() != ".flexsoc/manifest.json"} == original.manifest["files"]
    assert (restored / ".flexsoc/manifest.json").read_bytes() == compact.manifest_bytes
    assert prefs.read_bytes() == before
