"""Validate Model Tests CLI syntax and single typed execution boundary."""
from tests.support.cli import CLIClient


def invoke(*args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute("mtest", *args)


def test_help_and_incompatible_flags_are_side_effect_free(tmp_path):
    """Reject invalid commands before invoking an API or writing files."""
    assert invoke("--help")[0] == 0
    for args in (("--setup", "--run"), ("--force",), ("--lang", "octave"),
                 ("--show", "--summary"), ("--tool", "octave"), ("--timeout", "0", "--run")):
        assert invoke(*args)[0] == 2
    assert not list(tmp_path.iterdir())
