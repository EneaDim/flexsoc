"""Verify real scoped L1 publication, restoration and corrupt archive rejection."""
import json
from pathlib import Path

import pytest
from tests.support.cli import CLIClient
from tests.support.l1 import write
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.package.release import Release, PAYLOAD

def test_l1_scopes_and_package(common, tmp_path):
    """Qualify, save and load real native L1 results through the public CLI."""
    run = common
    cli = CLIClient()
    def command(stage, *args, workspace=run):
        """Select the workspace explicitly for each independent operation."""
        return cli.execute(stage, *args, "--ws", workspace, "--isolated", "--json")
    for bus in ("axi_lite", "tlul", "all"):
        result = command("qualify", "--run", "--level", "L1", "--itf", bus).require().json()
        assert result["status"] == "QUALIFIED", result
    assert command("qualify", "--show", "--level", "L1", "--itf", "axi_lite").require().json()["interfaces"] == ["axi_lite"]
    library = tmp_path / "library"
    release = Path(command("package", "--save", "--library", library, "--level", "L1", "--itf", "axi_lite").require().json()["path"])
    assert release.name == "1.0.0"
    manifest = json.loads((release / ".flexsoc/manifest.json").read_text())
    assert manifest["interfaces"] == ["axi_lite"]
    for flags, reason in (((), "exists"), (("--force",), "different identity or scope")):
        rejected = command("package", "--save", "--library", library, "--level", "L1", "--itf", "tlul", *flags)
        assert rejected.exit_code != 0 and reason in rejected.stderr
    assert not any("/tlul/" in p or "design/rtl" in p for p in manifest["files"])
    rejected = command("package", "--load", release, "--itf", "tlul", workspace=tmp_path / "bad")
    assert rejected.exit_code != 0 and "does not match" in rejected.stderr
    restored = tmp_path / "imported"
    assert command("package", "--load", release, workspace=restored).require().json()["interfaces"] == ["axi_lite"]
    assert command("qualify", "--show", "--level", "L1", "--itf", "axi_lite", workspace=restored).require().json()["status"] == "QUALIFIED"
    write(restored, "design/model/tiny_model.py", "x = 2")
    assert command("qualify", "--show", "--level", "L1", "--itf", "axi_lite", workspace=restored).require().json()["status"] == "STALE"
    assert not (release / "design/model/tiny_model.py").exists()
    with (release / PAYLOAD).open("ab") as archive:
        archive.write(b"tampered")
    rejected = command("package", "--load", release, workspace=tmp_path / "corrupt")
    assert rejected.exit_code != 0 and "corrupt package archive" in rejected.stderr


@pytest.mark.parametrize("case", ("duplicate", "traversal", "absolute", "symlink", "missing",
                                  "modified", "unlisted", "truncated", "dual-storage"))
def test_compact_rejects_invalid_payload(common, tmp_path, case):
    """Reject corrupt physical storage even if its outer archive digest is updated."""
    import stat
    import warnings
    import zipfile

    cli = CLIClient()
    cli.execute("qualify", "--run", "--ws", common, "--level", "L1", "--itf", "axi_lite", "--isolated").require()
    release = Path(cli.execute("package", "--save", "--ws", common, "--library", tmp_path / "lib",
                               "--level", "L1", "--itf", "axi_lite", "--isolated", "--json").require().json()["path"])
    payload = release / PAYLOAD
    manifest_path = release / ".flexsoc/manifest.json"
    manifest = json.loads(manifest_path.read_text())
    selected = "design/model/tiny_model.py"
    with zipfile.ZipFile(payload) as archive:
        members = {entry.filename: archive.read(entry) for entry in archive.infolist()}
    if case == "truncated":
        payload.write_bytes(payload.read_bytes()[:20])
    elif case == "dual-storage":
        write(release, selected, members[selected].decode())
    else:
        with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in members.items():
                if name == selected and case == "missing":
                    continue
                if name == selected and case == "symlink":
                    entry = zipfile.ZipInfo(name)
                    entry.create_system = 3
                    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                    archive.writestr(entry, data)
                else:
                    archive.writestr(name, b"modified" if name == selected and case == "modified" else data)
            if case == "duplicate":
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr(selected, members[selected])
            elif case in ("traversal", "absolute", "unlisted"):
                archive.writestr({"traversal": "../escaped", "absolute": "/escaped",
                                  "unlisted": "unlisted.txt"}[case], b"bad")
    manifest["storage"]["sha256"] = EvidenceStore.sha256(payload)
    manifest_path.write_text(json.dumps(manifest))
    destination = tmp_path / "restored"
    assert cli.execute("package", "--load", release, "--ws", destination, "--isolated").exit_code != 0
    assert not destination.exists()
    assert not (tmp_path / "escaped").exists()


def test_compact_preserves_logical_scope_and_provenance(common, tmp_path):
    """Convert a historical directory explicitly, restoring exactly its qualified bytes."""
    cli = CLIClient()
    cli.execute("qualify", "--run", "--ws", common, "--level", "L1", "--itf", "axi_lite", "--isolated").require()
    published = Path(cli.execute("package", "--save", "--ws", common, "--library", tmp_path / "new",
                                 "--level", "L1", "--itf", "axi_lite", "--isolated", "--json").require().json()["path"])
    original = Release(published)
    legacy = tmp_path / "legacy/tiny/1.0.0"
    original.materialize(legacy)
    metadata = {key: value for key, value in original.manifest.items() if key != "storage"}
    metadata["schema"] = 2
    (legacy / ".flexsoc/manifest.json").write_text(json.dumps(metadata))
    historical = Release(legacy)
    rejected = cli.execute("package", "--compact", legacy, "--library", tmp_path / "legacy", "--isolated")
    assert rejected.exit_code != 0 and "overlaps" in rejected.stderr
    compact = cli.execute("package", "--compact", legacy, "--library", tmp_path / "compact", "--isolated", "--json").require().json()
    assert compact["status"] == "COMPACTED" and compact["qualification"] == "HISTORICAL"
    compact_path = Path(compact["path"])
    verified = Release(compact_path)
    assert {key: value for key, value in verified.manifest.items() if key not in ("schema", "storage")} == {
        key: value for key, value in historical.manifest.items() if key != "schema"}
    assert Release(legacy).manifest_bytes == historical.manifest_bytes
    assert cli.execute("package", "--compact", legacy, "--library", tmp_path / "compact", "--isolated").exit_code != 0
    for index, source in enumerate((legacy, compact_path)):
        destination = tmp_path / f"loaded-{index}"
        restored = cli.execute("package", "--load", source, "--ws", destination, "--isolated", "--json").require().json()
        assert restored["qualification"] == "QUALIFIED"
        assert not (destination / PAYLOAD).exists()
        assert (destination / ".flexsoc/manifest.json").read_bytes() == Release(source).manifest_bytes
        assert {path.relative_to(destination).as_posix(): EvidenceStore.sha256(path)
                for path in destination.rglob("*") if path.is_file() and
                path.relative_to(destination).as_posix() != ".flexsoc/manifest.json"} == metadata["files"]
