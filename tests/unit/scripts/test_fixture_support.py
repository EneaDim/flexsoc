"""Exercise the fixture edit lifecycle with real generated verification support."""

import hashlib

import pytest

from scripts.run_ip_flow import seed_fixture
from tests.support.cli import CLIClient


@pytest.mark.parametrize("profile", ("single", "multi"))
def test_fixture_edit_preserves_local_support(tmp_path, profile):
    """A fixture replaces the starter scenario, not the shared runtime."""
    run = tmp_path / profile
    cli = CLIClient()
    common = ("--ws", run, "--isolated")
    cli.execute("config", "--init", "--name", "demo", "--version", "1.0.0", *common).require()
    cli.execute("config", "--validate", *common).require()
    cli.execute("rtest", "--setup", *common).require()

    functional = run / "dv/rtl/functional"
    support = functional / "support"
    original = {path: path.read_bytes() for path in support.glob("*.py")}
    assert {path.name for path in original} == {
        "__init__.py", "drivers.py", "export.py", "runtime.py", "scenario.py", "scoreboard.py"
    }
    scaffold = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in functional.rglob("*") if path.is_file()}
    starter = functional / "scenarios/functional.py"
    assert starter.is_file()

    seed_fixture(run, profile, "dv/rtl/functional", scaffold_hashes=scaffold)

    assert not starter.exists()
    assert (functional / "scenarios/smoke.py").is_file()
    assert {path: path.read_bytes() for path in support.glob("*.py")} == original
    # The second setup is the operation that failed after real RegGen/Model tests.
    cli.execute("rtest", "--setup", *common).require()
    assert not starter.exists()
    assert {path: path.read_bytes() for path in support.glob("*.py")} == original
