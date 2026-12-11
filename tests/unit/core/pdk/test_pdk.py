"""Exercise PDK selection and external file identity without asserting EDA correctness."""
import shutil

import pytest

from flexsoc.api.core.pdk.api import PDKAPI
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.pdk.catalogue import CATALOGUE
from flexsoc.tasks.core.pdk.pdk import PDKRequest
from flexsoc.tasks.core.pdk.views import Technology, accepted_technology
from flexsoc.tasks.impl.orfs import physical_config, DEFAULT_PHYSICAL
from flexsoc.tasks.syn.syn import SynTask
from flexsoc.tasks.signoff.signoff import SignoffTask
from flexsoc.tasks.syn.common import ASICRequest, external_hashes
from tests.support.cli import CLIClient


@pytest.fixture
def platform(tmp_path, monkeypatch):
    """Create tiny input-view files for resolver tests, not native EDA workloads."""
    root = tmp_path / "orfs"
    spec = CATALOGUE["nangate45"]
    folder = root / "flow/platforms" / spec.platform
    files = [root / "flow/Makefile", folder / "config.mk", folder / "rcx_patterns.rules",
             folder / "gds/cells.gds", *(folder / name for name in spec.lef),
             *(folder / name for _, name in spec.corners)]
    for path in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"resolver test input {path.name}\n")
    monkeypatch.setenv("ORFS_ROOT", str(root))
    return root


def test_catalogue_and_root_independent_defaults(monkeypatch):
    """Keep the old catalogue names and avoid implicit path defaults or guessed corners."""
    assert set(CATALOGUE) == {"nangate45", "sky130", "gf180mcu", "ihp-sg13g2", "asap7"}
    monkeypatch.delenv("ORFS_ROOT", raising=False)
    settings = Technology.defaults()
    assert settings["mapping_corner"] == "typical"
    with pytest.raises(ValueError, match="set ORFS_ROOT"):
        Technology.read(settings)
    for name in ("gf180mcu", "asap7"):
        with pytest.raises(ValueError, match="no configured digital views"):
            Technology.defaults(name)


def test_accept_relocate_and_detect_changed_views(platform, tmp_path, monkeypatch):
    """Keep selection portable while rejecting changed views and old native root references."""
    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    api = PDKAPI()
    assert api.execute(PDKRequest("setup", run, "nangate45")).status == "CREATED"
    settings = run / "pdk/settings.json"
    authored = settings.read_bytes()
    assert api.execute(PDKRequest("setup", run)).status == "PRESERVED"
    assert settings.read_bytes() == authored
    with pytest.raises(ValueError, match="existing PDK selection differs"):
        api.execute(PDKRequest("setup", run, "sky130"))
    result = api.execute(PDKRequest("validate", run))
    assert (result.status, result.freshness, result.integrity) == ("ACCEPTED", "CLEAN", "VERIFIED")
    manifest = run / "pdk/views.json"
    original = manifest.read_bytes()
    assert str(platform) not in original.decode() and str(platform) not in authored.decode()
    store = EvidenceStore(run)
    tech = accepted_technology(store)
    external = external_hashes(tech.files())
    new_root = tmp_path / "container" / "orfs"
    shutil.copytree(platform, new_root)
    monkeypatch.setenv("ORFS_ROOT", str(new_root))
    assert accepted_technology(store).orfs_root == new_root
    assert api.execute(PDKRequest("summary", run)).freshness == "CLEAN"
    assert not SynTask(ASICRequest("show", run)).current_technology(external)
    assert manifest.read_bytes() == original
    new_lib = accepted_technology(store).liberty
    new_lib.write_text("changed technology input\n")
    assert api.execute(PDKRequest("show", run)).freshness == "STALE"
    with pytest.raises(ValueError, match="PDK views are stale"):
        accepted_technology(store)
    assert manifest.read_bytes() == original
    assert api.execute(PDKRequest("validate", run)).freshness == "CLEAN"
    assert manifest.read_bytes() != original
    assert accepted_technology(store).liberty == new_lib
    manifest.write_text("{}\n")
    assert api.execute(PDKRequest("show", run)).freshness == "STALE"


def test_corners_and_relative_models(platform, tmp_path, monkeypatch):
    """Reject noncatalogued corners and resolve explicitly chosen local cell models."""
    data = Technology.defaults()
    data["hold_corner"] = "fast"
    with pytest.raises(ValueError, match="unsupported corner"):
        Technology.read(data)
    data["hold_corner"] = "typical"
    root = tmp_path / "pdk-models"
    root.mkdir()
    model = root / "cells.v"
    model.write_text("module cell; endmodule\n")
    monkeypatch.setenv("PDK_ROOT", str(root))
    data["cell_models"] = ["PDK_ROOT:cells.v"]
    tech = Technology.read(data)
    assert tech.cell_models == (model,)
    assert "PDK_ROOT:cells.v" in tech.inventory()["files"]
    for ref in ("PDK_ROOT:../cells.v", str(model), "PDK_ROOT:/cells.v", "PDK_ROOT:cells.lib"):
        data["cell_models"] = [ref]
        with pytest.raises(ValueError, match="cell model"):
            Technology.read(data)
    data["cell_models"] = []
    tech.liberty.unlink()
    with pytest.raises(ValueError, match="missing technology input"):
        Technology.read(data)


def test_consumers_use_central_selection(platform, tmp_path):
    """Keep stage settings technology-independent and generate the same Liberty for ORFS."""
    run = tmp_path / "run"
    CLIClient().execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    assert set(SynTask(ASICRequest("setup", run)).defaults()) == {"profile", "repair_jobs", "parameters"}
    assert set(SignoffTask(ASICRequest("setup", run)).defaults()) == {"test", "seed", "proof_depth", "activity", "duty"}
    tech = Technology.read(Technology.defaults())
    config = physical_config(tech, "demo", run / "mapped.v", run / "constraints.sdc", tmp_path / "config.mk", DEFAULT_PHYSICAL)
    assert f"export LIB_FILES := {tech.liberty}" in config.read_text()
    assert "export PLATFORM        = nangate45" in config.read_text()


def test_fetch_refuses_unsafe_or_existing_destination(platform):
    """Reject invalid commits and preexisting roots before any network access."""
    api = PDKAPI()
    with pytest.raises(ValueError, match="full lowercase"):
        api.execute(PDKRequest("fetch", name="nangate45", revision="main"))
    with pytest.raises(ValueError, match="already exists"):
        api.execute(PDKRequest("fetch", name="nangate45", revision="a" * 40))
    assert platform.is_dir()


def test_source_revision_matches_checkout_and_frozen_installation(platform, tmp_path, monkeypatch):
    """Record the actual revision from either checkout or frozen deployment metadata."""
    from flexsoc.tasks.core.pdk.views import source_revision

    revision = "a" * 40
    git = platform / ".git"
    git.mkdir()
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "packed-refs").write_text(f"{revision} refs/heads/main\n")
    assert source_revision(platform) == revision
    prefix = tmp_path / "toolchain"
    root = prefix / "share/orfs"
    root.parent.mkdir(parents=True)
    shutil.copytree(platform, root, ignore=shutil.ignore_patterns(".git"))
    marker = prefix / ".flexsoc/orfs.ref"
    marker.parent.mkdir()
    marker.write_text(revision + "\n")
    monkeypatch.setenv("FLEXSOC_TOOLCHAIN", str(prefix))
    assert source_revision(root) == revision
    assert Technology.read(Technology.defaults(), orfs_root=root).inventory() == Technology.read(Technology.defaults()).inventory()


@pytest.mark.parametrize("name", ("sky130", "ihp-sg13g2"))
def test_other_configured_platforms(name, tmp_path, monkeypatch):
    """Resolve explicit views and generate physical settings for configured PDKs."""
    root = tmp_path / "orfs"
    spec = CATALOGUE[name]
    folder = root / "flow/platforms" / spec.platform
    files = [root / "flow/Makefile", folder / "config.mk", folder / "rcx_patterns.rules",
             folder / "gds/cells.gds", *(folder / filename for filename in spec.lef),
             *(folder / filename for _, filename in spec.corners)]
    for path in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"resolver test input {path.name}\n")
    monkeypatch.setenv("ORFS_ROOT", str(root))
    selection = Technology.defaults(name)
    if name == "ihp-sg13g2":
        selection.update(setup_corner="slow", hold_corner="fast")
    tech = Technology.read(selection)
    config = physical_config(tech, "demo", tmp_path / "mapped.v", tmp_path / "constraints.sdc",
                             tmp_path / "config.mk", DEFAULT_PHYSICAL).read_text()
    assert f"export PLATFORM        = {spec.platform}" in config
    assert f"export LIB_FILES := {tech.liberty}" in config
    if name == "ihp-sg13g2":
        assert f"export SLOW_LIB_FILES := {tech.corners['slow']}" in config
        assert f"export FAST_LIB_FILES := {tech.corners['fast']}" in config


def test_fetch_exact_local_git_commit(platform, tmp_path, monkeypatch):
    """Exercise actual Git fetch/checkout and atomic publication using local input files."""
    import subprocess
    from flexsoc.tasks.core.pdk import install
    from flexsoc.tasks.core.pdk.views import source_revision

    def git(*args):
        """Execute real local Git commands and return their observed stdout."""
        return subprocess.run(["git", "-C", str(platform), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    git("init")
    git("add", ".")
    git("-c", "user.name=FlexSoC Test", "-c", "user.email=test@example.invalid", "commit", "-m", "test input views")
    revision = git("rev-parse", "HEAD")
    destination = tmp_path / "fetched-orfs"
    monkeypatch.setenv("ORFS_ROOT", str(destination))
    monkeypatch.setattr(install, "ORFS_REPOSITORY", str(platform))
    result = PDKAPI().execute(PDKRequest("fetch", name="nangate45", revision=revision))
    assert result.status == "FETCHED"
    assert source_revision(destination) == revision
    assert Technology.read(Technology.defaults()).inventory() == Technology.read(Technology.defaults(), orfs_root=platform).inventory()
