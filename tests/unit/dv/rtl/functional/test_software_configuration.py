"""Exercise C export with actual templates and native host compilation."""
import json
import shutil
import subprocess

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.templates.engine import templates


@pytest.fixture
def workspace(tmp_path, monkeypatch, capsys):
    """Seal isolated component inputs; RegGen itself is exercised by integration tests."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    cli = FlexSoCCLI()

    def invoke(*args, ok=True):
        code = cli([*args, "--ws", str(run)])
        capture = capsys.readouterr()
        assert (code == 0) == ok, (args, capture.out, capture.err)
        return json.loads(capture.out) if ok and "--json" in args else capture.err

    invoke("config", "--init", "--name", "demo")
    invoke("config", "--itf", "tlul")
    settings = run / ".fx/settings.json"
    data = json.loads(settings.read_text())
    data["csr_banks"] = {bank: {"block": bank} for bank in ("cfg", "dsp")}
    settings.write_text(json.dumps(data))
    csr = run / "design/rtl/csr"
    (csr / "py").mkdir(parents=True)
    (csr / "sw").mkdir()
    domains = []
    for bank, offset in (("cfg", 4), ("dsp", 12)):
        domains.append({"name": bank, "registers": [
            {"name": name, "offset": addr, "reset": 0, "mask": 255,
             "fields": [{"name": "VALUE", "lsb": 0, "msb": 7, "swaccess": access,
                         "hwaccess": "hro", "reset": 0}]}
            for name, addr, access in (("CTRL", offset, "rw"), ("STATUS", 0, "ro"))]})
        # Minimal register constants for an isolated template/component test.
        # No RegGen or EDA executable is replaced or claimed to have run.
        (csr / f"{bank}.hjson").write_text(json.dumps({"name": bank, "registers": []}))
        (csr / "sw" / f"{bank}_regs.h").write_text("/* Component test: no constants consumed. */\n")
        for suffix, template in ((".h", "driver_header.h.j2"), (".c", "driver_generic.c.j2")):
            (csr / "sw" / f"{bank}{suffix}").write_text(templates.render(
                f"design/rtl/csr/{template}", bank=bank, guard=f"{bank.upper()}_H"))
    regmap = csr / "py/demo_regmap.py"
    regmap.write_text(templates.render("design/rtl/csr/regmap.py.j2", top="demo", top_repr="'demo'",
        source_names="cfg.hjson, dsp.hjson", primary_domain_repr="'cfg'",
        readable_repr="('rw', 'ro')", writable_repr="('rw',)", domains=domains))
    store = EvidenceStore(run)

    def paths(*files):
        return {p.relative_to(run).as_posix(): p for p in files}

    store.publish("record", "design/rtl/csr/py", paths(settings, *csr.glob("*.hjson")), paths(regmap))
    store.publish("record", "design/rtl/csr/sw", paths(*csr.glob("*.hjson")), paths(*sorted((csr / "sw").iterdir())))
    scenarios = run / "dv/rtl/functional/scenarios"
    scenarios.mkdir(parents=True)
    (scenarios / "__init__.py").write_text("")
    authored = scenarios / "smoke.py"
    authored.write_text('''from flexsoc.tasks.dv.rtl.functional.tests import Register, Scenario, Testbench

async def sequence(tb: Testbench) -> None:
    raise AssertionError("C export must never execute the sequence")

def build(seed=1):
    return Scenario("smoke", sequence, seed=seed, csr_config=(
        Register("write", "CTRL", seed),
        Register("expect", "cfg.CTRL", seed),
        Register("write", "dsp.CTRL", 42),
        Register("poll", "dsp.STATUS", 1, mask=1, timeout_cycles=99),
    ))
''')
    invoke("rtest", "--validate")
    return run, store, authored, invoke


def test_export_compiles_and_executes_static_configuration(workspace, tmp_path):
    """Compile both real generated C drivers and execute against host memory."""
    run, store, _, invoke = workspace
    result = invoke("rtest", "--export-c", "--test", "smoke", "--seed", "7", "--json")
    assert result["status"] == "GENERATED" and result["interface"] == "all"
    assert result["evidence_state"] == "CLEAN"
    from pathlib import Path
    header, source = map(Path, result["outputs"])
    assert "99 bus cycles; not a software time bound" in source.read_text()
    assert not (run / "dv/rtl/functional/interfaces").exists()
    assert store.inspect_one("dv/rtl/functional/software/smoke-7").freshness == "CLEAN"
    assert result["outputs"] == invoke("rtest", "--export-c", "--test", "smoke", "--seed", "7", "--json")["outputs"]
    cc = shutil.which("cc")
    if not cc:
        pytest.skip("native host C compiler unavailable")
    main = tmp_path / "main.c"
    main.write_text(f'''#include <assert.h>
#include "{header.name}"
int main(void) {{
    uint32_t first[4] = {{0}}, second[4] = {{1}};
    cfg_device_t cfg;
    dsp_device_t dsp;
    cfg_init(&cfg, (uintptr_t)first);
    dsp_init(&dsp, (uintptr_t)second);
    assert(demo_smoke_7_configure(&cfg, &dsp, 2) == 0);
    assert(first[1] == 7 && second[3] == 42);
    second[0] = 0;
    assert(demo_smoke_7_configure(&cfg, &dsp, 2) == -4);
    assert(demo_smoke_7_configure(&cfg, &dsp, 0) == -4);
    return 0;
}}
''')
    sw = run / "design/rtl/csr/sw"
    executable = tmp_path / "native"
    subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(sw),
                    "-I", str(header.parent), str(main), str(source), str(sw / "cfg.c"),
                    str(sw / "dsp.c"), "-o", str(executable)], check=True, timeout=30)
    subprocess.run([str(executable)], check=True, timeout=5)
    source.write_text(source.read_text() + "/* user edit */\n")
    assert "refusing to overwrite" in invoke("rtest", "--export-c", "--test", "smoke", "--seed", "7", ok=False)
    assert source.read_text().endswith("/* user edit */\n")


@pytest.mark.parametrize("replacement,message", [
    ('Register("write", "CTRL", seed, mask=1)', "masked writes"),
    ('Register("write", "dsp.STATUS", seed)', "not writable"),
    ('Register("write", "absent.CTRL", seed)', "unknown or invalid CSR bank"),
    ('Register("write", "CTRL", 1 << 32)', "32-bit value"),
])
def test_export_rejects_unsupported_configuration(workspace, replacement, message):
    run, _, authored, invoke = workspace
    authored.write_text(authored.read_text().replace('Register("write", "CTRL", seed)', replacement))
    assert "not current" in invoke("rtest", "--export-c", "--test", "smoke", ok=False)
    invoke("rtest", "--validate")
    assert message in invoke("rtest", "--export-c", "--test", "smoke", ok=False)
    assert not (run / "dv/rtl/functional/software").exists()


def test_export_requires_current_driver_and_explicit_scope(workspace):
    run, _, _, invoke = workspace
    assert "without --itf" in invoke("rtest", "--export-c", "--test", "smoke", "--itf", "tlul", ok=False)
    (run / "design/rtl/csr/sw/dsp.c").write_text("/* changed */\n")
    assert "fx csr --sw" in invoke("rtest", "--export-c", "--test", "smoke", ok=False)
    assert not (run / "dv/rtl/functional/software").exists()


def test_export_refuses_empty_or_unowned_output(workspace):
    run, _, authored, invoke = workspace
    original = authored.read_text()
    authored.write_text(original.split('    return Scenario')[0] + '    return Scenario("smoke", sequence, seed=seed)\n')
    invoke("rtest", "--validate")
    assert "no static csr_config" in invoke("rtest", "--export-c", "--test", "smoke", ok=False)
    authored.write_text(original)
    invoke("rtest", "--validate")
    folder = run / "dv/rtl/functional/software"
    folder.mkdir()
    unowned = folder / "demo_smoke_1_configure.c"
    unowned.write_text("/* authored file */\n")
    assert "refusing to overwrite" in invoke("rtest", "--export-c", "--test", "smoke", ok=False)
    assert unowned.read_text() == "/* authored file */\n"
