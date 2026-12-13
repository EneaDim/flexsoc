"""Verify native PULP closures and archived source relocation without changing releases."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
import re
import shutil
from pathlib import Path

import pytest

from flexsoc.tasks.core.package.release import Release
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.flist.flist import FilelistRequest, FilelistTask
from flexsoc.tasks.design.rtl.graph.graph import GraphRequest, GraphTask
from flexsoc.tasks.design.rtl.graph.ast import read_ast
from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.imports import ReleaseResolver

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/uart_axi_lite"
IPS = ("uart", "gpio", "rv_timer", "ethernet")
CHANGED = {"fifo_v3.sv", "lzc.sv", "rr_arb_tree.sv"}


@pytest.mark.parametrize("ip", IPS)
def test_released_axi_lite_rtl_elaborates_with_aligned_vendor(tmp_path, ip):
    """Re-elaborate archived RTL in a fresh development run, not a qualified import."""
    if shutil.which("slang") is None:
        pytest.skip("Slang unavailable")
    release = ROOT / "hw/ips" / ip / "1.0.0"
    archived = Release(release)
    before = (release / ".flexsoc/manifest.json").read_bytes()
    top = f"design/rtl/interfaces/axi_lite/{ip}.sv"
    archived.materialize(tmp_path, {".flexsoc/settings.json", top} | {
        name for name in archived.manifest["files"] if name.startswith((
            "design/rtl/core/", "design/rtl/csr/rtl/", "design/rtl/interfaces/axi_lite/csr/"))})
    result = FilelistTask(FilelistRequest("run", tmp_path, "axi_lite", project_root=ROOT)).run()
    assert result.status == "CLEAN"
    actual = json.loads(result.path.with_suffix(".f.json").read_text())["sources"]
    for path in (ROOT / "vendor/pulp/common_cells/src").glob("*.sv"):
        if path.name in CHANGED:
            assert actual[str(path)] == EvidenceStore.sha256(path)
    graph = GraphTask(GraphRequest("run", tmp_path, "axi_lite", project_root=ROOT)).run()
    assert graph.status == "CLEAN"
    # Slang runs from ROOT, although the development workspace is outside it.
    # Resolve the actual emitted AST against the native source inventory.
    ast = read_ast(graph.ast)
    sources = json.loads(result.path.with_suffix(".f.json").read_text())
    relocated = {old: ("packages/" + Path(old).relative_to(tmp_path).as_posix()
                       if Path(old).is_relative_to(tmp_path) else
                       "shared/" + Path(old).relative_to(ROOT).as_posix())
                 for old in (*sources["sources"], *sources["includes"])}
    packages = [item for unit in ast["design"]["members"] if unit.get("kind") == "CompilationUnit"
                for item in unit["members"] if item.get("kind") == "Package"]
    for definition in (*ast["definitions"], *packages):
        target = ReleaseResolver._definition_source(ip, definition["source_file"],
                                                     sources["sources"], relocated, {ROOT})
        if definition["name"] == ip:
            assert target == f"packages/{top}"
        assert target in {relocated[old] for old in sources["sources"]}
    unused = []
    for line in result.path.read_text().splitlines():
        if line.startswith("+incdir+"):
            directory = Path(line.removeprefix("+incdir+"))
            target = ReleaseResolver._include_root(directory, sources["includes"], relocated)
            if target is None:
                unused.append(directory)
    assert ROOT / "vendor/pulp/common_cells/include" in unused
    assert not (tmp_path / ".flexsoc/qualification").exists()
    assert (release / ".flexsoc/manifest.json").read_bytes() == before


def test_axi_lite_import_rejects_mismatched_pin(tmp_path):
    """Reject an explicitly changed shared dependency even after releases are republished."""
    settings = json.loads((FIXTURE.parent / "uart_tlul/settings.json").read_text())
    document = json.loads((FIXTURE / "soc.hjson").read_text())
    for instance in document["instances"]:
        instance["source"]["version"] = "1.0.0"
    composition = Composition.parse(document, settings)
    project = tmp_path / "project"
    shutil.copytree(ROOT / "vendor", project / "vendor")
    for name in ("pkgs", "prim", "prim_opentitan"):
        shutil.copytree(ROOT / "hw/ips" / name, project / "hw/ips" / name)
    for instance in composition.instances:
        # Corrupt the first shared source in the selected sealed closure. This
        # does not rely on the current release having an outdated Vendor pin.
        release = ROOT / "hw/ips" / instance.ip / instance.version
        archived = Release(release)
        manifest = archived.manifest
        selected = tmp_path / "closures" / instance.ip
        relative = "design/rtl/interfaces/axi_lite/flist/rtl.f.json"
        archived.materialize(selected, {relative})
        closure = json.loads((selected / relative).read_text())
        old = next(name for name in (*closure["sources"], *closure["includes"])
                   if name in manifest["external_files"])
        # The package records an absolute archived path; keep only its known namespace.
        relative = re.search(r"/(vendor/.*|hw/ips/(?:pkgs|prim|prim_opentitan)/.*)$", old).group(1)
        source = project / relative
        original = source.read_bytes()
        try:
            source.write_bytes(original + b"\n// Intentional fingerprint mismatch in a private copy.\n")
            with pytest.raises(ValueError, match="dependency fingerprint mismatch"):
                ReleaseResolver(ROOT / "hw/ips", project, tmp_path / "selected").release(instance)
        finally:
            source.write_bytes(original)
