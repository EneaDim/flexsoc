"""Verify functional Trace -> Qualification -> Save -> Load through public CLI."""
from tests.support.cli import CLIClient
from scripts.run_ip_flow import seed_fixture, fixture_settings
import json
import re
from pathlib import Path

import pytest
from flexsoc.tasks.core.evidence.sources import model_files, spec_files


def command(*args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient(external=True).execute(*args)


@pytest.mark.parametrize("profile,case_count", (
    ("single", 6), ("multi", 5), ("ethernet", 60),
    ("gpio", 3), ("rv_timer", 4), ("uart", 8),
))
def test_l1_release_and_reload(tmp_path, monkeypatch, profile, case_count):
    """Build, qualify, save and load real Model Tests L1 release as a directory."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    source = tmp_path / "runs" / f"{profile}_demo"
    monkeypatch.setenv("FLEXSOC_WS", str(source))
    monkeypatch.delenv("FLEXSOC_ISOLATED", raising=False)
    seed_fixture(source, profile, "spec", "design/model", "dv/model")
    config = fixture_settings(profile)
    name = config["name"]
    version = config["version"]
    status, stdout, stderr = command("config", "--init", "--name", name, "--version", version)
    assert status == 0, (stdout, stderr)
    (source / ".flexsoc/settings.json").write_text(json.dumps(config), encoding="utf-8")
    commands = [
        ("config", "--validate"),
        ("config", "--level", "L1"),
        ("spec", "--validate"),
        ("model", "--validate"),
        ("mtest", "--validate"), ("mtest", "--run"),
        ("trace", "--run"), ("qualify", "--run"),
    ]
    for invocation in commands:
        status, stdout, stderr = command(*invocation)
        assert status == 0, (invocation, stdout, stderr)
    trace = json.loads(command("trace", "--show", "--json")[1])
    assert trace["freshness"] == "CLEAN"
    assert trace["model_covered"] >= 1
    result = json.loads(command("mtest", "--show", "--json")[1])
    assert result["status"] == "PASS" and len(result["cases"]) == case_count
    assert set(result["cases"].values()) == {"PASS"}
    library = tmp_path / "hw/ips"
    status, stdout, stderr = command("package", "--save", "--library", library)
    assert status == 0, (stdout, stderr)
    release = library / name / version
    assert (release / ".flexsoc/manifest.json").is_file()
    assert not list(release.glob("*.zip"))
    restored = tmp_path / "runs/restored_demo"
    status, stdout, stderr = command("package", "--load", release, "--ws", restored)
    assert status == 0, (stdout, stderr)
    for path in (*spec_files(source / "spec"), *model_files(source / "design/model"),
                 *model_files(source / "dv/model")):
        assert (restored / path.relative_to(source)).read_bytes() == path.read_bytes()
    assert json.loads(command("config", "--summary", "--json")[1])["run_dir"] == str(source)
    monkeypatch.setenv("FLEXSOC_WS", str(restored))
    assert json.loads(command("mtest", "--show", "--json")[1])["status"] == "PASS"
    assert json.loads(command("qualify", "--show", "--json")[1])["status"] == "QUALIFIED"
    # The shell selects the imported run; views never rerun tests.
    assert json.loads(command("config", "--summary", "--json")[1])["run_dir"] == str(restored)
    assert command("package", "--load", release, "--ws", restored)[0] != 0
    # Imported releases are readable, but edits invalidate their stored qualification.
    model = restored / f"design/model/{name}_model.py"
    model.write_text(model.read_text() + "\n# local change\n")
    status, output, error = command("qualify", "--show")
    assert status == 0, error
    assert "STALE" in output and "qualified source snapshot" in output


def test_l1_rejects_invalid_coverage_and_corrupt_release(tmp_path, monkeypatch):
    """Refuse L1 with missing links and reject a tampered saved file."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "runs/demo"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    seed_fixture(run, "single", "spec", "design/model", "dv/model")
    for args in (("config", "--init", "--ws", run, "--name", "demo", "--version", "1.0.0"),
                 ("config", "--validate"), ("spec", "--validate"),
                 ("model", "--validate"), ("mtest", "--validate"),
                 ("mtest", "--run")):
        assert command(*args)[0] == 0, args
    plan = run / "spec/testplan.yaml"
    plan.write_text(plan.read_text().replace("qualification_level: L1", "qualification_level: L2"))
    assert command("spec", "--validate")[0] == 0
    assert command("trace", "--run")[0] == 0
    assert command("qualify", "--run")[0] != 0
    assert command("package", "--save", "--library", tmp_path / "hw/ips")[0] != 0


def test_package_rejects_tampered_release(tmp_path, monkeypatch):
    """Reject loading a library release if a file no longer matches its manifest."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "runs/demo"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    seed_fixture(run, "single", "spec", "design/model", "dv/model")
    for args in (("config", "--init", "--ws", run, "--name", "demo", "--version", "1.0.0"),
                 ("config", "--validate"), ("spec", "--validate"),
                 ("model", "--validate"), ("mtest", "--validate"), ("mtest", "--run"),
                 ("trace", "--run"), ("qualify", "--run")):
        assert command(*args)[0] == 0, args
    library = tmp_path / "hw/ips"
    assert command("package", "--save", "--library", library)[0] == 0
    release = library / "demo/1.0.0"
    # An explicit save --force may replace a verified library release.
    assert command("package", "--save", "--library", library)[0] != 0
    assert command("package", "--save", "--library", library, "--force")[0] == 0
    with (release / ".flexsoc/payload.zip").open("ab") as payload:
        payload.write(b"TAMPERED")
    assert command("package", "--load", release, "--ws", tmp_path / "runs/imported")[0] != 0
    assert not (tmp_path / "runs/imported").exists()


def test_ethernet_l1_qualification_from_fixture(tmp_path, monkeypatch):
    """Qualify the real Ethernet Model fixture with aligned functional Testplan links."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "runs/ethernet_2_0_0"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    seed_fixture(run, "ethernet", "spec", "design/model", "dv/model")
    for args in (("config", "--init", "--ws", run, "--name", "ethernet", "--version", "1.0.0"),
                 ("config", "--validate"), ("spec", "--validate"),
                 ("model", "--validate")):
        assert command(*args)[0] == 0, args
    for args in (("mtest", "--validate"), ("mtest", "--run"),
                 ("trace", "--run"), ("qualify", "--run")):
        status, stdout, stderr = command(*args)
        assert status == 0, (args, stdout, stderr)
    report = json.loads(command("trace", "--show", "--json")[1])
    assert report["model_covered"] >= 9
    assert not report["unmapped"]
    library = tmp_path / "hw/ips"
    assert command("package", "--save", "--library", library)[0] == 0
    assert (library / "ethernet/1.0.0/.flexsoc/qualification/L1/qualification.json").is_file()






def test_documentary_spec_roundtrip(tmp_path, monkeypatch):
    """Carry customer source bytes and explicit document references through a real L1 release."""
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    seed_fixture(run, "single", "spec", "design/model", "dv/model")
    # Authored opaque data must survive the same qualification and release closure.
    model_data = {"design/model/coefficients.dat": b"\x01\x02\xff",
                  "dv/model/reference.mat": b"\x00\x10\xff"}
    for name, data in model_data.items():
        (run / name).write_bytes(data)
    spec = run / "spec"
    customer = spec / "cds/product.md"
    customer.parent.mkdir()
    # The customer's prose need not use FlexSoC identifiers. Keep the actual
    # fixture specification; only replace its heading convention.
    original = (spec / "cds.md").read_text()
    customer.write_text(re.sub(r"^(#{2,4}\s+)CDS-\d{3}\s*[—-]?\s*", r"\1", original, flags=re.M))
    (spec / "cds.md").unlink()
    tds = spec / "tds.md"
    tds.write_text(re.sub(r"^CDS refs:.*$", "CDS refs: cds/product.md", tds.read_text(), flags=re.M))
    # Opaque byte fixtures exercise hashing and copying, not document parsing.
    attachments = {"cds/targets.xlsx": b"PK\x00\xff opaque workbook fixture",
                   "cds/diagrams/system.pdf": b"%PDF-1.4\nopaque binary fixture\x00\xff"}
    for name, content in attachments.items():
        path = spec / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    tds.write_text(tds.read_text().replace("CDS refs: cds/product.md", "CDS refs: cds/product.md, cds/targets.xlsx, cds/diagrams/system.pdf#page=1", 1))

    def execute(*args, expected=0):
        """Run public commands against the active shell context."""
        code, out, err = command(*args, "--json")
        assert code == expected, (args, out, err)
        return json.loads(out)

    execute("config", "--init", "--name", "demo", "--version", "1.0.0")
    execute("config", "--validate")
    for stage in ("spec", "model", "mtest"):
        execute(stage, "--validate")
    execute("mtest", "--run")
    trace = execute("trace", "--run")
    assert not trace["issues"] and trace["model_covered"] > 0
    assert any("cds/diagrams/system.pdf#page=1" in row["cds"] for row in execute("trace", "--show")["rows"])
    assert execute("qualify", "--run")["status"] == "QUALIFIED"
    review = Path(execute("mtest", "--report")["html_report"])
    payload = json.loads(review.read_text().split('id="model-data">', 1)[1].split('</script>', 1)[0])
    sources = {item["name"]: item for item in payload["sources"]}
    for name in attachments:
        item = sources[f"spec/{name}"]
        assert item["text"] == "" and item["url"] and not item["matches_execution"]
    for name in model_data:
        assert sources[name]["matches_execution"] and sources[name]["text"] == ""
    original_inputs = {path.relative_to(spec): path.read_bytes() for path in spec.rglob("*") if path.is_file()}
    # The conservative authored model inventory detects newly added bytes.
    extra = run / "design/model/extra.dat"
    extra.write_bytes(b"new")
    assert execute("model", "--show")["freshness"] == "STALE"
    assert execute("mtest", "--show")["freshness"] == "STALE"
    assert execute("trace", "--show")["freshness"] == "STALE"
    assert execute("qualify", "--show")["status"] == "STALE"
    extra.unlink()
    added = spec / "cds/extra.txt"
    added.write_text("new customer input")
    assert execute("spec", "--show")["freshness"] == "STALE"
    assert execute("trace", "--show")["freshness"] == "STALE"
    assert execute("qualify", "--show")["status"] == "STALE"
    assert execute("mtest", "--show")["freshness"] == "CLEAN"
    records = {item["stage"]: item for item in execute("evidence", "--show")["stages"]}
    assert records["dv/reports/model"]["freshness"] == "STALE"
    added.unlink()
    # A modification or removal also invalidates the dependent records.
    path = spec / "cds/targets.xlsx"
    for content in (b"modified", None):
        if content is None:
            path.unlink()
        else:
            path.write_bytes(content)
        assert execute("trace", "--show")["freshness"] == "STALE"
        assert execute("qualify", "--show")["status"] == "STALE"
    path.write_bytes(attachments["cds/targets.xlsx"])
    assert execute("qualify", "--show")["status"] == "QUALIFIED"
    library = tmp_path / "library"
    execute("package", "--save", "--library", library)
    restored = tmp_path / "restored"
    execute("package", "--load", library / "demo/1.0.0", "--ws", restored)
    for relative, content in original_inputs.items():
        assert (restored / "spec" / relative).read_bytes() == content
    for name, data in model_data.items():
        assert (restored / name).read_bytes() == data
    monkeypatch.setenv("FLEXSOC_WS", str(restored))
    assert execute("qualify", "--show")["status"] == "QUALIFIED"
