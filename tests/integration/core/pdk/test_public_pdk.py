"""Exercise the public PDK CLI and native frontend contract."""
import shutil
import subprocess

import pytest

from tests.support.cli import CLIClient


def test_public_pdk_cli(tmp_path, monkeypatch):
    """Expose read-only catalogue/help and explicit selection without an installed PDK."""
    monkeypatch.delenv("ORFS_ROOT", raising=False)
    client = CLIClient(external=True)
    run = tmp_path / "run"
    help_text = client.execute("pdk", "-h").require().stdout
    assert "PRODUCTION" in help_text and all(flag in help_text for flag in ("--revision", "--revisions", "--views", "--provider"))
    result = client.execute("pdk", "--list", "--json", "--isolated").require().json()
    assert len(result["details"]) == 5
    assert not any(item["available"] for item in result["details"].values())
    assert not run.exists()
    client.execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    args = ("pdk", "--ws", run, "--json", "--isolated")
    assert client.execute(*args, "--setup", "--name", "nangate45").require().json()["status"] == "CREATED"
    before = {p.relative_to(run): p.read_bytes() for p in run.rglob("*") if p.is_file()}
    assert client.execute(*args, "--setup").require().json()["status"] == "PRESERVED"
    assert client.execute(*args, "--summary").require().json()["status"] == "MISSING"
    assert "ORFS_ROOT" in client.execute(*args, "--validate").require(1).stderr
    assert {p.relative_to(run): p.read_bytes() for p in run.rglob("*") if p.is_file()} == before
    client.execute(*args, "--setup", "--validate").require(2)


@pytest.mark.eda
def test_native_yosys_builtin_slang(tmp_path):
    """Elaborate an actual SystemVerilog design without loading the obsolete plugin."""
    yosys = shutil.which("yosys")
    if yosys is None:
        pytest.skip("pinned Yosys not installed")
    source = tmp_path / "demo.sv"
    source.write_text("module demo(input logic a, output logic y); assign y = a; endmodule\n")
    result = subprocess.run([yosys, "-Q", "-T", "-p", f"read_slang --top demo {source}; hierarchy -check -top demo; check"],
                            capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Found and reported 0 problems" in result.stdout
