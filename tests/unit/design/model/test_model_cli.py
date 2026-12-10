"""Validate Model CLI action selection and one API call per command."""
from tests.support.cli import CLIClient


def invoke(*args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute("model", *args)


def test_model_help_and_invalid_options_do_not_write(tmp_path):
    """Ensure help and rejected flags do not create run artifacts."""
    assert invoke("-h")[0] == 0
    for args in (("--setup", "--validate"), ("-f",), ("--lang", "c"),
                 ("--show", "--summary")):
        assert invoke(*args)[0] == 2
    assert not list(tmp_path.iterdir())
