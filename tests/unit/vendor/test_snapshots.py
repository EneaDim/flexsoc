"""Verify checked-in vendor identities and reject altered or extra files."""
import shutil

import pytest

from flexsoc.tasks.vendor.vendor import verify_snapshot
from tests.support.paths import REPOSITORY


@pytest.mark.parametrize("name", ("opentitan_tlgen", "opentitan_vendor"))
def test_snapshot_content(name, tmp_path):
    """Verify actual checked-in bytes and reject a mutation in an isolated copy."""
    verify_snapshot(REPOSITORY, name)
    root = tmp_path / "vendor"
    root.mkdir()
    shutil.copytree(REPOSITORY / "vendor" / name, root / name)
    shutil.copyfile(REPOSITORY / "vendor" / f"{name}.lock.json", root / f"{name}.lock.json")
    verify_snapshot(tmp_path, name)
    extra = root / name / "unexpected.py"
    extra.write_text("# unexpected source\n")
    with pytest.raises(ValueError, match="inventory mismatch"):
        verify_snapshot(tmp_path, name)
    extra.unlink()
    path = root / name / "LICENSE"
    path.write_text("altered license\n")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_snapshot(tmp_path, name)


def test_no_duplicate_util():
    """Only the pinned RegGen tree supplies validation for the vendored TLGen."""
    assert not (REPOSITORY / "src/util").exists()
    assert not (REPOSITORY / "vendor/opentitan_tlgen/util/reggen").exists()
    assert (REPOSITORY / "vendor/opentitan_reggen/util/reggen/validate.py").is_file()
