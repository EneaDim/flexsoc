"""Inspect real installed tools and reject unsafe vendor requests through the CLI."""
from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY as TEST_REPOSITORY

import json
from pathlib import Path



def invoke(*args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(*args)


def test_doctor_probes_installed_toolchain_without_writing(tmp_path):
    """Inspect actual executable discovery without assuming tool installation."""
    repository = TEST_REPOSITORY
    status, output, error = invoke("doctor", "--project-root", repository, "--show", "--json")
    assert status in (0, 2), error
    report = json.loads(output)
    assert report["tools"]
    for tool in report["tools"]:
        assert tool["status"] in {"OK", "MISMATCH", "MISSING", "UNKNOWN"}
        if tool["status"] == "MISSING":
            assert not tool["executable"]
        elif tool["executable"]:
            assert Path(tool["executable"]).exists()
    assert not (tmp_path / ".flexsoc").exists()


def test_doctor_ref_only_lock_cannot_claim_unverified_revision(tmp_path):
    """Read a reference-only pin with actual tool probing and no fake banners."""
    lock = tmp_path / "src/flexsoc/tasks/core/toolchain/toolchain.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text("OPENROAD_REF_PREFIX=notarealrevision123\n", encoding="utf-8")
    status, output, error = invoke("doctor", "--project-root", tmp_path, "--show", "--json")
    assert status in (0, 2), error
    tools = json.loads(output)["tools"]
    assert len(tools) == 1
    assert tools[0]["status"] in {"UNKNOWN", "MISSING"}


def test_vendor_rejects_missing_manifest_without_running_importer(tmp_path):
    """Reject missing inputs via the real CLI before any network access."""
    status, _, error = invoke("vendor", "--project-root", tmp_path, "--fetch", "demo")
    assert status != 0 and "missing vendor manifest" in error
    assert not (tmp_path / "vendor").exists()


def test_vendor_rejects_invalid_identifier_and_existing_destination(tmp_path):
    """Reject unsafe identifiers and destinations through the actual Task."""
    status, _, error = invoke("vendor", "--project-root", tmp_path, "--fetch", "../escape")
    assert status != 0 and "invalid vendor name" in error
    directory = tmp_path / "vendor"
    directory.mkdir()
    (directory / "demo.vendor.hjson").write_text("{}", encoding="utf-8")
    (directory / "demo.lock.hjson").write_text("{}", encoding="utf-8")
    importer = tmp_path / "vendor/opentitan_vendor/util/vendor.py"
    importer.parent.mkdir(parents=True)
    importer.write_text("", encoding="utf-8")
    (directory / "demo").mkdir()
    status, _, error = invoke("vendor", "--project-root", tmp_path, "--fetch", "demo")
    assert status != 0 and "already exists" in error
