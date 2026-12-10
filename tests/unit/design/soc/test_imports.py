"""Verify selected real published releases and materialized Evidence."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import copy
import json
import shutil
from pathlib import Path

import pytest

from flexsoc.tasks.design.soc.composition import Composition
from flexsoc.tasks.design.soc.imports import ReleaseResolver, validate_bindings
from flexsoc.tasks.design.soc.interconnect.topology import Topology
from flexsoc.tasks.design.soc.soc import SocRequest, SocTask

ROOT = TEST_REPOSITORY
FIXTURE = ROOT / "tests/fixtures/soc/uart_tlul"
LIBRARY = ROOT / "hw/ips"


@pytest.fixture(scope="module")
def verified_inputs(tmp_path_factory):
    """Resolve real sealed UART/GPIO/timer inputs, not a synthetic qualified package."""
    settings = json.loads((FIXTURE / "settings.json").read_text())
    document = json.loads((FIXTURE / "soc.hjson").read_text())
    xbar = json.loads((FIXTURE / "xbar.hjson").read_text())
    composition = Composition.parse(document, settings)
    resolver = ReleaseResolver(LIBRARY, ROOT, tmp_path_factory.mktemp("selected"))
    data = resolver.resolve(composition)
    data["definitions"] = resolver.definitions
    return settings, document, xbar, composition, resolver, data


def test_verified_selection_and_source_order(verified_inputs):
    """Retain exact historical scope and deduplicate ordered shared RTL definitions."""
    settings, _, xbar, composition, _, data = verified_inputs
    assert set(data["releases"]) == {"uart/1.0.0/tlul", "gpio/1.0.0/tlul", "rv_timer/1.0.0/tlul"}
    assert data["instances"]["uart0"]["scope"] == "SCOPE_GAP"
    assert data["instances"]["gpio0"]["scope"] == data["instances"]["timer0"]["scope"] == "QUALIFIED"
    assert len(set(data["sources"])) == len(data["sources"])
    assert all(not Path(name).is_absolute() for name in data["files"])
    assert not any("ethernet" in name or "/dv/" in name for name in data["files"])
    for release in data["releases"].values():
        indices = [data["sources"].index(name) for name in release["sources"]]
        assert indices == sorted(indices)
    top = validate_bindings(composition, Topology.parse(xbar, composition, settings), data, settings)
    assert top["gpio_o"] == {"direction": "Out", "width": 4}
    assert "gpio_intr_i" not in top  # Explicit timer tie-off, not a top-level port.


def test_two_instances_share_one_release(verified_inputs, tmp_path):
    """Resolve a second instance without duplicating package definitions or sources."""
    settings, original, _, _, _, previous = verified_inputs
    document = copy.deepcopy(original)
    gpio = copy.deepcopy(document["instances"][1])
    gpio["name"] = "gpio1"
    document["instances"].append(gpio)
    resolver = ReleaseResolver(LIBRARY, ROOT, tmp_path / "selected")
    data = resolver.resolve(Composition.parse(document, settings))
    assert data["files"] == previous["files"]
    assert data["sources"] == previous["sources"]
    assert data["instances"]["gpio0"]["release"] == data["instances"]["gpio1"]["release"]


@pytest.mark.parametrize("case", ["window", "port", "tieoff", "output_collision", "selection", "endpoint", "host"])
def test_reject_incompatible_bindings(verified_inputs, case):
    """Reject claims not supported by the actual archived wrapper and CSR aperture."""
    settings, document, xbar, _, _, data = verified_inputs
    document, xbar = copy.deepcopy(document), copy.deepcopy(xbar)
    if case == "window":
        xbar["nodes"][1]["addr_range"][0]["size_byte"] = "0x1000"
    elif case == "port":
        document["instances"][1]["ports"]["invented_i"] = "invalid_i"
    elif case == "tieoff":
        document["instances"][2]["ports"]["gpio_intr_i"] = "1'b0"
    elif case == "output_collision":
        document["instances"][1]["ports"]["cio_gpio_en_o"] = "gpio_o"
    elif case == "selection":
        document["instances"][0]["parameters"]["EnableHost"] = 0
    elif case == "endpoint":
        document["instances"][1]["endpoints"][0]["name"] = "unresolved"
        xbar["nodes"][1]["endpoint"] = "gpio0.unresolved"
    else:
        # The actual CSR type is not an allowed host endpoint.
        document["instances"][0]["endpoints"][0]["name"] = "other"
        xbar["nodes"][0]["endpoint"] = "uart0.other"
    composition = Composition.parse(document, settings)
    topology = Topology.parse(xbar, composition, settings)
    with pytest.raises(ValueError):
        validate_bindings(composition, topology, data, settings)


def test_reject_unknown_parameter_and_conflicting_versions(verified_inputs, tmp_path):
    """Refuse unknown parameter choices and ambiguous module versions."""
    settings, document, _, _, _, _ = verified_inputs
    bad = copy.deepcopy(document)
    bad["instances"][0]["parameters"]["Unknown"] = 1
    with pytest.raises(ValueError, match="unknown parameter"):
        ReleaseResolver(LIBRARY, ROOT, tmp_path / "selected").resolve(Composition.parse(bad, settings))
    bad = copy.deepcopy(document)
    extra = copy.deepcopy(bad["instances"][1])
    extra["name"] = "gpio1"
    extra["source"]["version"] = "2.0.0"
    bad["instances"].append(extra)
    with pytest.raises(ValueError, match="conflicting versions"):
        ReleaseResolver(LIBRARY, ROOT, tmp_path / "selected").resolve(Composition.parse(bad, settings))


def test_missing_external_dependency_and_symlink(verified_inputs, tmp_path):
    """Do not recover missing external artifacts by searching arbitrary paths."""
    _, _, _, composition, _, _ = verified_inputs
    with pytest.raises(ValueError, match="unsafe package file"):
        ReleaseResolver(LIBRARY, tmp_path, tmp_path / "selected").resolve(composition)
    alias = tmp_path / "alias"
    alias.symlink_to(LIBRARY, target_is_directory=True)
    with pytest.raises(ValueError, match="unsafe path"):
        ReleaseResolver(alias, ROOT, tmp_path / "selected")


def test_corrupt_real_package(verified_inputs, tmp_path):
    """Detect modified sealed artifacts in a private copy of an actual release."""
    settings, document, _, _, _, _ = verified_inputs
    package = tmp_path / "gpio/1.0.0"
    shutil.copytree(LIBRARY / "gpio/1.0.0", package)
    (package / ".flexsoc/settings.json").write_text("{}\n")
    composition = Composition.parse({"schema": 1, "instances": [document["instances"][1]]}, settings)
    with pytest.raises(ValueError, match="corrupt package file"):
        ReleaseResolver(tmp_path, ROOT, tmp_path.parent / (tmp_path.name + "-selected")).resolve(composition)


def test_materialize_and_reimport_verified_outputs(verified_inputs, tmp_path):
    """Exercise real publication, read-only inventory inspection and safe replacement."""
    settings, _, _, _, resolver, data = verified_inputs
    run = tmp_path / "run"
    (run / ".flexsoc").mkdir(parents=True)
    (run / ".flexsoc/settings.json").write_text(json.dumps(settings))
    (run / "design/soc").mkdir(parents=True)
    task = SocTask(SocRequest("import", run))
    task.materialize_import(data, resolver)
    observed = task.result("READ", False)
    assert (observed.imported.state, observed.imported.freshness, observed.imported.integrity) == (
        "RECORDED", "CLEAN", "VERIFIED")
    assert observed.accepted.integrity == "MISSING"
    assert observed.imports == data
    assert len(observed.imported.outputs) == len(data["files"]) + 1
    task.materialize_import(data, resolver)
    assert task.result("READ", False).imports == data
    unrelated = task.dependencies / "untracked.txt"
    unrelated.write_text("Do not delete.\n")
    with pytest.raises(ValueError, match="untracked"):
        task.materialize_import(data, resolver)
    assert unrelated.read_text() == "Do not delete.\n"
    unrelated.unlink()
    target = task.dependencies / data["sources"][0]
    target.write_text(target.read_text() + "\n// Changed locally.\n")
    observed = task.result("READ", False)
    assert observed.imported.freshness == "STALE" and observed.imported.integrity == "VERIFIED"
    assert observed.imports is None
    with pytest.raises(ValueError, match="not clean and verified"):
        task.materialize_import(data, resolver)


@pytest.mark.parametrize("reference, namespace", (
    ("/archive/users/dev/runs/gpio/design/rtl/gpio.sv", "packages/gpio/1.0.0/design/rtl/gpio.sv"),
    ("../../runs/gpio/design/rtl/gpio.sv", "packages/gpio/1.0.0/design/rtl/gpio.sv"),
    ("hw/ips/pkgs/gpio.sv", "shared/hw/ips/pkgs/gpio.sv"),
    ("vendor/pulp/gpio.sv", "shared/vendor/pulp/gpio.sv"),
))
def test_archived_definition_paths(reference, namespace, tmp_path, monkeypatch):
    """Resolve absolute and project-relative AST references without the original filesystem."""
    project = Path("/archive/users/dev/github/flexsoc")
    paths = {
        "/archive/users/dev/runs/gpio/design/rtl/gpio.sv": "packages/gpio/1.0.0/design/rtl/gpio.sv",
        f"{project}/hw/ips/pkgs/gpio.sv": "shared/hw/ips/pkgs/gpio.sv",
        f"{project}/vendor/pulp/gpio.sv": "shared/vendor/pulp/gpio.sv",
    }
    monkeypatch.chdir(tmp_path)
    assert ReleaseResolver._definition_source("gpio", reference, paths, paths, {project}) == namespace


def test_archived_definition_rejects_unsealed_and_ambiguous_paths():
    """Never recover by basename or resolve a relative path against an ambiguous project."""
    project = Path("/old/flexsoc")
    path = f"{project}/hw/ips/pkgs/gpio.sv"
    sources = {path: "shared/hw/ips/pkgs/gpio.sv"}
    for reference in ("gpio.sv", "other/gpio.sv", "../unsealed/gpio.sv", "/new/flexsoc/hw/ips/pkgs/gpio.sv"):
        with pytest.raises(ValueError, match="unresolved definition source"):
            ReleaseResolver._definition_source("gpio", reference, sources, sources, {project})
    for roots in (set(), {project, Path("/other/flexsoc")}):
        with pytest.raises(ValueError, match="ambiguous original project"):
            ReleaseResolver._definition_source("gpio", "hw/ips/pkgs/gpio.sv", sources, sources, roots)


def test_archived_include_roots():
    """Omit unconsumed search paths but preserve the exact hierarchy of consumed headers."""
    project = Path("/old/flexsoc")
    root = project / "vendor/pulp/axi/include"
    old = str(root / "axi/assign.svh")
    relocated = {old: "shared/vendor/pulp/axi/include/axi/assign.svh"}
    assert ReleaseResolver._include_root(root, relocated, relocated) == "shared/vendor/pulp/axi/include"
    assert ReleaseResolver._include_root(root / "axi", relocated, relocated) == "shared/vendor/pulp/axi/include/axi"
    assert ReleaseResolver._include_root(project / "vendor/pulp/common_cells/include", relocated, relocated) is None
    with pytest.raises(ValueError, match="cannot relocate include root"):
        ReleaseResolver._include_root(root, relocated, {old: "shared/assign.svh"})
    extra = {**relocated, str(root / "axi/other.svh"): "packages/axi/axi/other.svh"}
    with pytest.raises(ValueError, match="unresolved include root"):
        ReleaseResolver._include_root(root, extra, extra)


def test_relocated_library_and_working_directory(verified_inputs, tmp_path, monkeypatch):
    """Import the same sealed release from an independent library and arbitrary cwd."""
    _, _, _, composition, _, _ = verified_inputs
    instance = next(item for item in composition.instances if item.ip == "gpio")
    library = tmp_path / "library"
    package = library / "gpio/1.0.0"
    shutil.copytree(LIBRARY / "gpio/1.0.0", package)
    original = ReleaseResolver(LIBRARY, ROOT, tmp_path / "selected")
    expected = original.release(instance)
    monkeypatch.chdir(tmp_path)
    relocated = ReleaseResolver(library, ROOT, tmp_path / "relocated-selected")
    assert relocated.release(instance) == expected
    assert relocated.definitions == original.definitions
    for name, (source, digest) in relocated.files.items():
        assert digest == original.files[name][1]
        if name.startswith("shared/"):
            assert source.is_relative_to(ROOT)
        else:
            assert (source.is_relative_to(package) or
                    source.is_relative_to(tmp_path / "relocated-selected"))


def test_compact_selected_closure_matches_directory_release(verified_inputs, tmp_path):
    """Import the same real qualified RTL and AST from a compact release without restoring DV."""
    from flexsoc.tasks.core.package.package import PackageRequest, PackageTask
    from flexsoc.tasks.core.package.release import Release, PAYLOAD

    settings, _, xbar, composition, original, expected = verified_inputs
    library = tmp_path / "compact-library"
    for ip in ("uart", "gpio", "rv_timer"):
        source = LIBRARY / ip / "1.0.0"
        verified = Release(source)
        if verified.manifest["schema"] == 2:
            result = PackageTask(PackageRequest("compact", source=source, library=library)).run()
            assert result.status == "COMPACTED"
        else:
            shutil.copytree(source, library / ip / "1.0.0")
        compact = Release(library / ip / "1.0.0")
        assert compact.manifest["files"] == verified.manifest["files"]
        assert (compact.directory / PAYLOAD).is_file()
        assert not (compact.directory / "design").exists()
        assert not (compact.directory / "dv").exists()
    scratch = tmp_path / "selected"
    resolver = ReleaseResolver(library, ROOT, scratch)
    data = resolver.resolve(composition)
    assert data["sources"] == expected["sources"]
    assert resolver.definitions == original.definitions
    assert data["instances"] == expected["instances"]
    assert {k: v for k, v in data["files"].items() if not k.endswith("/.flexsoc/manifest.json")} == {
        k: v for k, v in expected["files"].items() if not k.endswith("/.flexsoc/manifest.json")}
    assert validate_bindings(composition, Topology.parse(xbar, composition, settings), data, settings) == (
        validate_bindings(composition, Topology.parse(xbar, composition, settings), expected, settings))
    assert all(not path.is_relative_to(library) for path in scratch.rglob("*"))
    assert not any("dv" in path.relative_to(scratch).parts for path in scratch.rglob("*"))
    assert len(list(scratch.rglob("ast.json"))) == 3
    assert not any("axi_lite" in path.relative_to(scratch).parts for path in scratch.rglob("*"))
    run = tmp_path / "run"
    (run / ".flexsoc").mkdir(parents=True)
    (run / ".flexsoc/settings.json").write_text(json.dumps(settings))
    (run / "design/soc").mkdir(parents=True)
    task = SocTask(SocRequest("import", run))
    data["definitions"] = resolver.definitions
    task.materialize_import(data, resolver)
    result = task.result("READ", False)
    assert (result.imported.state, result.imported.freshness, result.imported.integrity) == (
        "RECORDED", "CLEAN", "VERIFIED")
