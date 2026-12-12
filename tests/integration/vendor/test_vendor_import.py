"""Exercise the actual locked importer on a local Git repository."""
import json
import shutil
import subprocess

import pytest

from tests.support.cli import CLIClient
from tests.support.paths import REPOSITORY


def test_vendor_fetch_exact_local_commit(tmp_path):
    """Import the locked commit, not a newer upstream HEAD, through the public CLI."""
    pytest.importorskip("hjson")
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    subprocess.run(["git", "init", "-q", upstream], check=True)
    source = upstream / "data.txt"
    source.write_text("locked content\n")
    subprocess.run(["git", "-C", upstream, "add", "data.txt"], check=True)
    commit = ["git", "-C", upstream, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm"]
    subprocess.run([*commit, "first"], check=True)
    revision = subprocess.check_output(["git", "-C", upstream, "rev-parse", "HEAD"], text=True).strip()
    source.write_text("new content\n")
    subprocess.run(["git", "-C", upstream, "add", "data.txt"], check=True)
    subprocess.run([*commit, "second"], check=True)
    project = tmp_path / "project"
    vendor = project / "vendor"
    vendor.mkdir(parents=True)
    shutil.copytree(REPOSITORY / "vendor/opentitan_vendor", vendor / "opentitan_vendor")
    shutil.copyfile(REPOSITORY / "vendor/opentitan_vendor.lock.json", vendor / "opentitan_vendor.lock.json")
    upstream_data = {"url": str(upstream), "rev": revision}
    lock = vendor / "demo.lock.hjson"
    lock.write_text(json.dumps({"upstream": upstream_data}))
    manifest = vendor / "demo.vendor.hjson"
    manifest.write_text(json.dumps({"name": "demo", "target_dir": "demo", "upstream": upstream_data,
                                    "mapping": [{"from": "data.txt", "to": "data.txt"}]}))
    before = lock.read_bytes()
    CLIClient().execute("vendor", "--project-root", project, "--fetch", "demo").require()
    assert (vendor / "demo/data.txt").read_text() == "locked content\n"
    assert lock.read_bytes() == before
