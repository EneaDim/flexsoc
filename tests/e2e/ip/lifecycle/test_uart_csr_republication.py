"""Republish the real historical UART release through public FlexSoC commands."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = TEST_REPOSITORY


@pytest.mark.e2e
def test_uart_software_only_republication(tmp_path):
    """Regenerate only software and verify every sealed hardware artifact is unchanged."""
    tools = ("fx", "gcc", "yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout")
    missing = [name for name in tools if not shutil.which(name)]
    missing += [name for name in ("hjson", "mako") if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("native release prerequisites unavailable: " + ", ".join(missing))
    release = ROOT / "hw/ips/uart/1.0.0"
    manifest = json.loads((release / ".flexsoc/manifest.json").read_text())
    run = tmp_path / "uart"
    environment = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "xdg"))

    def execute(*args):
        """Invoke the actual CLI and fail on any native or gate error."""
        result = subprocess.run(["fx", *map(str, args), "--isolated", "--json"], cwd=ROOT,
                                env=environment, capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (args, result.stdout, result.stderr)
        return json.loads(result.stdout)

    execute("package", "--load", release, "--ws", run)
    execute("csr", "--sw", "--force", "--ws", run)
    sw = run / "design/rtl/csr/sw"
    expected = {"uart_regs.h", "uart.h", "uart.c"}
    assert {path.name for path in sw.iterdir()} == expected
    subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                    "-c", str(sw / "uart.c"), "-o", str(tmp_path / "uart.o")], check=True, timeout=30)
    evidence = execute("evidence", "--show", "--ws", run)
    entry = next(item for item in evidence["stages"] if item["stage"] == "design/rtl/csr/sw")
    assert (entry["state"], entry["freshness"], entry["integrity"]) == ("RECORDED", "CLEAN", "VERIFIED")
    assert {Path(name).name for name in entry["outputs"]} == expected
    decision = execute("qualify", "--run", "--level", "L2", "--itf", "all", "--ws", run)
    assert decision["status"] == "QUALIFIED", decision
    for name, digest in manifest["files"].items():
        if name.startswith(("design/rtl/csr/sw/", ".flexsoc/evidence/design/rtl/csr/sw/", ".flexsoc/qualification/L2/")):
            continue
        assert hashlib.sha256((run / name).read_bytes()).hexdigest() == digest, name
    library = tmp_path / "library"
    execute("package", "--save", "--level", "L2", "--itf", "all", "--ws", run, "--library", library)
    new_release = library / "uart/1.0.0"
    new_manifest = json.loads((new_release / ".flexsoc/manifest.json").read_text())
    assert {Path(name).name for name in new_manifest["files"] if name.startswith("design/rtl/csr/sw/")} == expected
    shutil.rmtree(run)
    loaded = execute("package", "--load", new_release, "--ws", tmp_path / "reloaded")
    assert loaded["qualification"] == "QUALIFIED"
