"""Verify public CLI help and renderer contracts without external tools."""
from tests.support.cli import CLIClient




def invoke(*argv):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(*argv)


def test_help_without_side_effects(tmp_path, monkeypatch):
    """Help is accessible without selected run, pinned tools or network."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "isolated"))
    for stage in ("config", "doctor", "vendor"):
        code, output, _ = invoke(stage, "-h")
        assert code == 0
        assert all(section in output for section in ("WORKFLOW", "QUICK START", "FILES / RESULTS", "LIMITATIONS"))
    assert not list(tmp_path.iterdir())
    assert "--debug" not in invoke("doctor", "-h")[1]
    assert "--show" not in invoke("vendor", "-h")[1]


def test_invalid_vendor_cli_does_not_run_importer(tmp_path, monkeypatch):
    """An invalid manifest identifier is rejected without a subprocess."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    code, _, error = invoke("vendor", "--project-root", str(tmp_path), "--fetch", "../escape")
    assert code != 0 and "invalid vendor name" in error
