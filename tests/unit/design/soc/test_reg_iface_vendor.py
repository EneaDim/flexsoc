"""Check the aligned native RegIface implementation and its materialized headers."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import hashlib

from flexsoc.tasks.design.soc.imports import ReleaseResolver

ROOT = TEST_REPOSITORY


def test_reg_cut_vendor_mapping(tmp_path):
    """Use the original pinned reg_cut, with its real macro include closure."""
    current = ROOT / "vendor/pulp/register_interface/src/reg_cut.sv"
    assert hashlib.sha256(current.read_bytes()).hexdigest() == "b527cd80851be3cf572f419cb62d7661f1435847d3d8aa3e158fbfd3d0ed2fe5"
    resolver = ReleaseResolver(ROOT / "hw/ips", ROOT, tmp_path / "selected")
    includes = resolver.reg_iface_dependencies()
    for library, header in (("common_cells", "registers.svh"),
                            ("register_interface", "assign.svh")):
        prefix = f"shared/vendor/pulp/{library}/include"
        assert prefix in includes
        assert f"{prefix}/{library}/{header}" in resolver.files
    assert not any("reg_cut/0001" in name for name in resolver.files)
