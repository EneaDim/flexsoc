"""Republish current qualified UART hardware without regenerating hardware artifacts."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from flexsoc.tasks.core.package.release import Release
from tests.support.paths import REPOSITORY


@pytest.mark.e2e
def test_uart_software_only_republication(tmp_path):
    """Qualify all interfaces, then regenerate only software in a restored workspace."""
    tools = ("fx", "gcc", "slang", "verilator", "verilator_coverage", "cocotb-config", "make",
             "yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout")
    modules = ("cocotb", "cocotbext", "hjson", "mako", "mistletoe")
    missing = [name for name in tools if not shutil.which(name)]
    missing += [name for name in modules if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("native release prerequisites unavailable: " + ", ".join(missing))
    environment = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "xdg"))

    def execute(*args):
        """Invoke the actual CLI and fail on any native or gate error."""
        result = subprocess.run(["fx", *map(str, args), "--isolated", "--json"], cwd=REPOSITORY,
                                env=environment, capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (args, result.stdout, result.stderr)
        return json.loads(result.stdout)

    # Build the release using the current flow and actual native results. The
    # historical library entry is covered independently by portability tests.
    source = tmp_path / "authored"
    original_library = tmp_path / "original_library"
    workflow_log = tmp_path / "workflow.log"
    with workflow_log.open("w", encoding="utf-8") as log:
        workflow = subprocess.run([
            sys.executable, str(REPOSITORY / "scripts/run_ip_flow.py"),
            "--profile", "uart", "--flow", "full", "--itf", "all",
            "--languages", "python", "--formal", "--run", str(source),
            "--library", str(tmp_path / "l1_library"),
        ], cwd=REPOSITORY, env=environment, stdout=log, stderr=subprocess.STDOUT,
            text=True, timeout=7200)
    assert workflow.returncode == 0, (workflow_log, workflow_log.read_text()[-16000:])
    candidate = source.with_name(f"{source.name}_l1_reloaded")
    interfaces = ("reg_iface", "tlul", "axi_lite")
    for interface in interfaces:
        for stage in ("cdc", "rdc"):
            common = ("--itf", interface, "--ws", candidate)
            before = execute(stage, "--summary", *common)
            assert before["technical_status"] in {"PASS", "REVIEW"}, before
            assert (before["freshness"], before["integrity"], before["upstream"]) == (
                "CLEAN", "VERIFIED", "CLEAN"), before
            # These decisions exercise the release lifecycle in a disposable
            # test workspace; they do not represent engineering sign-off.
            if before["review"]["status"] == "OPEN":
                execute(stage, "--accept", "all", "-m",
                        "Test-only acceptance for UART republication; not engineering sign-off",
                        "--reviewer", "pytest", "--reference", "test_uart_software_only_republication",
                        *common)
            closed = execute(stage, "--summary", "--require-closed", *common)
            assert closed["review"]["status"] in {"PASS", "PASS_REVIEWED"}, closed
            assert closed["technical_status"] == before["technical_status"]
            assert closed["review"]["snapshot"] == before["review"]["snapshot"]
    formal = execute("formal", "--summary", "--scope", "csr", "--itf", "all",
                     "--require-eligible", "--ws", candidate)
    assert formal["acceptance"] == "ELIGIBLE", formal
    decision = execute("qualify", "--run", "--level", "L2", "--itf", "all", "--ws", candidate)
    assert decision["status"] == "QUALIFIED", decision
    execute("package", "--save", "--level", "L2", "--itf", "all", "--ws", candidate,
            "--library", original_library)
    release = original_library / "uart/1.0.0"
    original = Release(release)
    assert original.manifest["level"] == "L2"
    assert set(original.manifest["interfaces"]) == set(interfaces)
    run = tmp_path / "uart"
    shutil.rmtree(candidate)
    loaded = execute("package", "--load", release, "--ws", run)
    assert loaded["qualification"] == "QUALIFIED", loaded

    # Force a real software regeneration; the other sealed inputs and results
    # must stay byte-for-byte identical, without running hardware producers.
    sw = run / "design/rtl/csr/sw"
    (sw / "uart.c").unlink()
    stale = execute("evidence", "--show", "--ws", run)
    assert {entry["stage"] for entry in stale["stages"] if entry["freshness"] == "STALE"} == {
        "design/rtl/csr/sw"}
    execute("csr", "--sw", "--force", "--ws", run)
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
    mutable = ("design/rtl/csr/sw/", ".fx/evidence/design/rtl/csr/sw/", ".fx/qualification/L2/")
    unchanged = {name: digest for name, digest in original.manifest["files"].items()
                 if not name.startswith(mutable)}
    assert any(name.startswith("design/rtl/interfaces/") for name in unchanged)
    for name, digest in unchanged.items():
        assert hashlib.sha256((run / name).read_bytes()).hexdigest() == digest, name
    library = tmp_path / "library"
    execute("package", "--save", "--level", "L2", "--itf", "all", "--ws", run, "--library", library)
    new_release = library / "uart/1.0.0"
    new_manifest = Release(new_release).manifest
    assert set(new_manifest["interfaces"]) == set(interfaces)
    assert {Path(name).name for name in new_manifest["files"] if name.startswith("design/rtl/csr/sw/")} == expected
    assert {name: digest for name, digest in new_manifest["files"].items()
            if not name.startswith(mutable)} == unchanged
    assert Release(release).manifest_bytes == original.manifest_bytes
    shutil.rmtree(run)
    loaded = execute("package", "--load", new_release, "--ws", tmp_path / "reloaded")
    assert loaded["qualification"] == "QUALIFIED", loaded
