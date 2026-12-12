"""Test the actual public CLI lifecycle without requiring a technology installation."""
from pathlib import Path
import pytest

from tests.support.cli import CLIClient


@pytest.mark.parametrize("command,scope", (("syn", ()), ("impl", ()), *((name, ("--stage", stage)) for stage in ("post_syn", "post_impl")
                                             for name in ("sta", "power_estimate", "gls", "power_analysis", "fusion", "eqy"))))
def test_public_asic_lifecycle(command, scope, tmp_path):
    """Exercise CLI help, setup preservation, no implicit validation and read-only views."""
    client = CLIClient(external=True)
    run = tmp_path / "run"
    assert "PRODUCTION" in client.execute(command, "-h").require().stdout
    assert not run.exists()
    client.execute("config", "--init", "--name", "demo", "--ws", run, "--isolated").require()
    args = (command, *scope, "--itf", "reg_iface", "--ws", run, "--isolated", "--json")
    result = client.execute(*args, "--setup").require().json()
    assert result["status"] == "CREATED"
    settings = Path(result["settings"])
    before = {p.relative_to(run): p.read_bytes() for p in run.rglob("*") if p.is_file()}
    assert client.execute(*args, "--setup").require().json()["status"] == "PRESERVED"
    assert client.execute(*args, "--show").require().json()["status"] == "NOT_RUN"
    assert {p.relative_to(run): p.read_bytes() for p in run.rglob("*") if p.is_file()} == before
    assert "ACCEPTED/CLEAN/VERIFIED" in client.execute(*args, "--run").require(1).stderr
    assert settings.read_bytes() == before[settings.relative_to(run)]
    client.execute(*args, "--setup", "--run").require(2)
