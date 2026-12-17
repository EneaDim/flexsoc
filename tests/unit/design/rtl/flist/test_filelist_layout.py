"""Filelist outputs belong to the interface and consume actual RTL inputs."""
import json
import shutil
from pathlib import Path

import pytest

from flexsoc.tasks.design.rtl.flist.flist import read_source_seed
from flexsoc.tasks.design.rtl.flist.flist import Filelist
from tests.support.cli import CLIClient


def test_filelist_has_dedicated_artifact_folder(tmp_path):
    """Locate filelist, manifest, and log without running another Task."""
    run = tmp_path / "run"
    settings = run / ".fx/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"name": "demo"}), encoding="utf-8")
    task = Filelist(run, "reg_iface")
    folder = run / "design/rtl/interfaces/reg_iface/flist"
    assert task.path == folder / "rtl.f"
    assert task.manifest == folder / "rtl.f.json"
    assert task.log == folder / "slang.log"
    assert task.seed == run / ".fx/rtl/reg_iface/inputs.f"
    assert task.inspect().status == "MISSING"
    assert not folder.exists()


@pytest.mark.parametrize("mode", ("top_only", "custom_core", "explicit_seed"))
def test_filelist_consumes_actual_inputs(tmp_path, mode):
    """Run real Slang on standalone tops, unrelated filenames and source seeds."""
    if shutil.which("slang") is None:
        pytest.skip("Slang unavailable")
    run = tmp_path / "run"
    project = tmp_path / "empty_project"
    project.mkdir()
    settings = run / ".fx/settings.json"
    settings.parent.mkdir(parents=True)
    config = {"name": "demo"}
    variant = run / "design/rtl/interfaces/reg_iface"
    variant.mkdir(parents=True)
    top = variant / "demo.sv"
    if mode == "top_only":
        top.write_text("module demo(input logic d_i, output logic d_o); assign d_o=d_i; endmodule\n")
        core = None
    else:
        top.write_text("module demo(input logic d_i, output logic d_o); engine u_core(.d_i, .d_o); endmodule\n")
        if mode == "custom_core":
            config["rtl_core"] = {"file": "custom/entry.sv", "module": "engine"}
            core = run / "design/rtl/core/custom/entry.sv"
        else:
            core = run / "other_sources/unrelated.sv"
            seed = run / ".fx/rtl/reg_iface/inputs.f"
            seed.parent.mkdir(parents=True)
            seed.write_text(core.relative_to(run).as_posix() + "\n")
        core.parent.mkdir(parents=True)
        core.write_text("module engine(input logic d_i, output logic d_o); assign d_o=d_i; endmodule\n")
    settings.write_text(json.dumps(config))
    result = CLIClient().execute("flist", "--run", "--ws", run, "--itf", "reg_iface",
                                 "--project-root", project, "--isolated", "--json").require().json()
    task = Filelist(run, "reg_iface", project)
    assert result["status"] == "CLEAN" and str(top) in result["sources"]
    if core:
        assert str(core) in result["sources"]
    assert not (run / ".fx/evidence/design/rtl/interfaces").exists()
    assert not (variant / "sources.f").exists()
    before = task.path.read_bytes()
    assert task.inspect().status == "CLEAN" and task.path.read_bytes() == before
    extra = run / "design/rtl/core/additional.sv"
    extra.parent.mkdir(parents=True, exist_ok=True)
    extra.write_text("module additional; endmodule\n")
    assert task.inspect().status == ("CLEAN" if mode == "explicit_seed" else "STALE")
    extra.unlink()
    assert task.inspect().status == "CLEAN"
    if mode == "explicit_seed":
        seed.write_text("# changed input\n" + core.relative_to(run).as_posix())
    else:
        top.write_text(top.read_text() + "// changed input\n")
    assert task.inspect().status == "STALE"
    assert task.path.read_bytes() == before


def test_seed_rejects_traversal(tmp_path):
    """Reject seed entries that are not confined to the selected workspace."""
    run = tmp_path / "run"
    settings = run / ".fx/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{"name":"demo"}')
    task = Filelist(run, "reg_iface")
    task.seed.parent.mkdir(parents=True)
    task.seed.write_text("../../outside.sv\n")
    with pytest.raises(ValueError, match="run-relative"):
        read_source_seed(task.run_dir, task.seed)


def test_seed_rejects_symlinked_directory(tmp_path):
    """Reject an ordered input file reached through a symlinked metadata directory."""
    run = tmp_path / "run"
    settings = run / ".fx/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{"name":"demo"}')
    task = Filelist(run, "reg_iface")
    external = tmp_path / "external"
    external.mkdir()
    (external / "inputs.f").write_text("# external input\n")
    task.seed.parent.parent.mkdir()
    task.seed.parent.symlink_to(external, target_is_directory=True)
    with pytest.raises(ValueError, match="unsafe source seed"):
        read_source_seed(task.run_dir, task.seed)


def test_filelist_retains_native_include_root(tmp_path):
    """Preserve a library include root needed to resolve a namespaced macro header."""
    if shutil.which("slang") is None:
        pytest.skip("Slang unavailable")
    project = tmp_path / "project"
    root = project / "vendor/pulp/common_cells/include"
    header = root / "common_cells/registers.svh"
    header.parent.mkdir(parents=True)
    header.write_text("`define DRIVE assign q_o = d_i;\n")
    run = tmp_path / "run"
    settings = run / ".fx/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{"name":"demo"}')
    top = run / "design/rtl/interfaces/reg_iface/demo.sv"
    top.parent.mkdir(parents=True)
    top.write_text('`include "common_cells/registers.svh"\n'
                   'module demo(input logic d_i, output logic q_o); `DRIVE endmodule\n')
    result = CLIClient().execute("flist", "--run", "--ws", run, "--itf", "reg_iface",
                                 "--project-root", project, "--isolated", "--json").require().json()
    assert result["status"] == "CLEAN"
    assert f"+incdir+{root}" in Path(result["path"]).read_text().splitlines()
    assert str(header) in result["include_dirs"]


def test_source_seed_setup_is_editable_and_non_destructive(tmp_path):
    """Setup authors only an ordered seed and never claims a Slang result."""
    run = tmp_path / 'run'
    settings = run / '.fx/settings.json'
    settings.parent.mkdir(parents=True)
    settings.write_text('{"name":"demo"}')
    closure = Filelist(run, 'reg_iface')
    closure.core.parent.mkdir(parents=True)
    closure.core.write_text('module demo_core; endmodule\n')
    top = closure.variant / 'demo.sv'
    top.parent.mkdir(parents=True)
    top.write_text('module demo; demo_core u_core(); endmodule\n')
    args = ('--ws', run, '--itf', 'reg_iface', '--isolated')
    result = CLIClient().execute('flist', '--setup', *args, '--json').require().json()
    assert result['status'] == 'MISSING'
    assert result['seed'] == str(closure.seed)
    assert closure.core.relative_to(run).as_posix() in closure.seed.read_text().splitlines()
    assert top.relative_to(run).as_posix() not in closure.seed.read_text().splitlines()
    assert not closure.path.exists()
    assert not (run / '.fx/evidence/design/rtl/flist').exists()
    closure.seed.write_text('# Authored edit\n' + closure.seed.read_text())
    before = (closure.seed.read_bytes(), closure.seed.stat().st_mtime_ns)
    CLIClient().execute('flist', '--setup', *args).require()
    assert (closure.seed.read_bytes(), closure.seed.stat().st_mtime_ns) == before
