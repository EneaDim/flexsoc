"""Check CSR Python driver generation contracts without simulated EDA tools."""
from __future__ import annotations

import pytest
import asyncio
import json
import importlib.util
import sys

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.templates.engine import templates


def test_csr_py_and_rtest_options(capsys):
    """Expose the new public actions and reject conflicting options."""
    cli = FlexSoCCLI()
    assert cli(["csr", "-h"]) == 0
    assert "--py" in capsys.readouterr().out
    assert cli(["rtest", "-h"]) == 0
    output = capsys.readouterr().out
    assert all(item in output for item in ("--test", "--run", "--validate"))
    assert cli(["csr", "--py", "--sw"]) != 0
    assert cli(["rtest", "--test", "smoke"]) != 0
    assert cli(["rtest", "--run", "--validate"]) != 0


def test_generated_csr_driver_uses_injected_bus(tmp_path):
    """Exercise the real template with a small in-memory bus, never an EDA stub."""
    folder = tmp_path / "generated"
    folder.mkdir()
    (folder / "demo_regmap.py").write_text(templates.render(
        "design/rtl/csr/regmap.py.j2", top="demo", top_repr="'demo'",
        source_names="demo.hjson", primary_domain_repr="'clk_i'",
        readable_repr="('rw', 'ro')", writable_repr="('rw',)",
        domains=[{"name": "clk_i", "registers": [{
            "name": "CTRL", "offset": 4, "reset": 0, "mask": 255,
            "fields": [{"name": "ENABLE", "lsb": 0, "msb": 0,
                        "swaccess": "rw", "hwaccess": "hro", "reset": 0}]},
            {"name": "STATUS", "offset": 8, "reset": 0, "mask": 255,
             "fields": [{"name": "BUSY", "lsb": 0, "msb": 0,
                         "swaccess": "ro", "hwaccess": "hrw", "reset": 0}]}]}]
    ), encoding="utf-8")
    sys.path.insert(0, str(folder))
    try:
        spec = importlib.util.spec_from_file_location("demo_regmap", folder / "demo_regmap.py")
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)

        class Bus:
            """Collect register transactions in memory for this pure template test."""

            def __init__(self):
                """Initialize an isolated register store."""
                self.memory = {}

            async def write(self, offset, value):
                """Record a bus write at the supplied offset."""
                self.memory[offset] = value

            async def read(self, offset):
                """Return a previously written value by offset."""
                return self.memory.get(offset, 0)

        bus = Bus()
        csr = module.CSR(bus)
        asyncio.run(csr.write("CTRL", ENABLE=1))
        assert bus.memory == {4: 1}
        asyncio.run(csr.expect("CTRL", 1))
        try:
            asyncio.run(csr.write("STATUS", 1))
        except ValueError as exc:
            assert "not writable" in str(exc)
        else:
            raise AssertionError("read-only register must reject write")
    finally:
        sys.path.remove(str(folder))
        sys.modules.pop("demo_regmap", None)


def test_rtest_refuses_unproduced_csr_python_map(tmp_path, monkeypatch, capsys):
    """Require an explicit CSR producer instead of triggering it during setup."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    run = tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    cli = FlexSoCCLI()
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    capsys.readouterr()
    assert cli(["csr", "--setup"]) == 0
    assert cli(["rtest", "--setup"]) == 0
    assert cli(["rtest", "--validate"]) != 0
    assert not (run / "design/rtl/csr/py").exists()
    config = run / ".flexsoc/settings.json"
    before = config.stat().st_mtime_ns
    capsys.readouterr()
    assert cli(["rtest", "--summary", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["evidence_state"] == "MISSING"
    assert config.stat().st_mtime_ns == before


def test_generated_single_file_preserves_independent_csr_banks(tmp_path):
    """One generated module contains both banks and independently injected buses."""
    import importlib.util

    path = tmp_path / "demo_regmap.py"
    path.write_text(templates.render(
        "design/rtl/csr/regmap.py.j2", top="demo", top_repr="'demo'",
        source_names="cfg.hjson, dsp.hjson", primary_domain_repr="'cfg'",
        readable_repr="('rw', 'ro')", writable_repr="('rw',)",
        domains=[{"name": name, "registers": [{
            "name": "CTRL", "offset": offset, "reset": 0, "mask": 255,
            "fields": [{"name": "ENABLE", "lsb": 0, "msb": 0,
                        "swaccess": "rw", "hwaccess": "hro", "reset": 0}]}]}
                 for name, offset in (("cfg", 4), ("dsp", 12))]
    ), encoding="utf-8")
    assert not (tmp_path / "demo_csr.py").exists()
    spec = importlib.util.spec_from_file_location("demo_regmap", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        class Bus:
            def __init__(self):
                self.data = {}
            async def write(self, offset, value):
                self.data[offset] = value
            async def read(self, offset):
                return self.data.get(offset, 0)
        cfg_bus, dsp_bus = Bus(), Bus()
        cfg = module.CSR(cfg_bus, domain="cfg")
        dsp = module.CSR(dsp_bus, domain="dsp")
        asyncio.run(cfg.write("CTRL", ENABLE=1))
        asyncio.run(dsp.write("CTRL", ENABLE=1))
        asyncio.run(cfg.expect("CTRL", 1))
        asyncio.run(dsp.expect("CTRL", 1))
        assert cfg_bus.data == {4: 1} and dsp_bus.data == {12: 1}
        with pytest.raises(KeyError):
            module.CSR(Bus(), domain="rx")
    finally:
        sys.modules.pop("demo_regmap", None)
