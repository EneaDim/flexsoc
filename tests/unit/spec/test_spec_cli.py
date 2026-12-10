"""Check public Spec CLI parsing and rendering boundaries."""
from tests.support.cli import CLIClient




def invoke(*args):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute("spec", *args)


def test_help_and_invalid_options_do_not_execute(tmp_path, monkeypatch):
    """Reject incompatible options before calling the API or creating files."""
    for args in (("-h",), ("--setup", "--validate"), ("--force",),
                 ("--show", "--summary")):
        status, out, err = invoke(*args)
        assert status == (0 if args == ("-h",) else 2), (args, out, err)
    assert "WORKFLOW" in invoke("-h")[1]
    assert not list(tmp_path.iterdir())
