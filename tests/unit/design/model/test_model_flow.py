"""Exercise the real Model CLI lifecycle and run-local Evidence boundaries."""
from tests.support.cli import CLIClient
import json



def invoke(stage, *args, expected=0):
    """Invoke the public command and preserve its actual result streams."""
    return CLIClient().execute(stage, *args).require(expected).stdout


def test_model_setup_edit_validate_read_and_force(tmp_path):
    """Preserve authored edits until explicit force or acceptance."""
    run = tmp_path / "uart"
    output = json.loads(invoke("model", "--ws", run, "--setup", "--json"))
    assert output["status"] == "CREATED"
    assert output["integrity"] == "MISSING"
    invoke("model", "--ws", run, "--validate")
    source = run / "design/model/uart_model.py"
    assert source.is_file()
    evidence = run / ".flexsoc/evidence/design/model/evidence.json"
    source.write_text(source.read_text() + "\n# User edit\n")
    assert json.loads(invoke("model", "--ws", run, "--summary", "--json"))["freshness"] == "STALE"
    previous = evidence.read_bytes()
    invoke("model", "--ws", run, "--setup")
    assert "# User edit" in source.read_text() and evidence.read_bytes() == previous
    invoke("model", "--ws", run, "--validate")
    assert json.loads(invoke("model", "--ws", run, "--show", "--json"))["freshness"] == "CLEAN"
    snapshot = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (source, evidence)}
    invoke("model", "--ws", run, "--summary")
    invoke("model", "--ws", run, "--show", "--json")
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in snapshot} == snapshot
    invoke("model", "--ws", run, "--setup", "-f")
    assert "# User edit" not in source.read_text()
    assert json.loads(invoke("model", "--ws", run, "--summary", "--json"))["freshness"] == "STALE"
    invoke("model", "--ws", run, "--validate")
    assert json.loads(invoke("model", "--ws", run, "--summary", "--json"))["freshness"] == "CLEAN"


def test_model_partial_setup_does_not_accept_edited_sources(tmp_path):
    """Adding a new language must not refresh existing accepted edits."""
    run = tmp_path / "uart"
    invoke("model", "--ws", run, "--setup", "--lang", "python")
    invoke("model", "--ws", run, "--validate")
    source = run / "design/model/uart_model.py"
    source.write_text(source.read_text() + "\n# Edited\n")
    invoke("model", "--ws", run, "--setup", "--lang", "c")
    assert (run / "design/model/uart_model.c").exists()
    assert json.loads(invoke("model", "--ws", run, "--summary", "--json"))["freshness"] == "STALE"


def test_model_rejects_unsafe_paths(tmp_path):
    """Never write through a symlinked source or stage directory."""
    run = tmp_path / "uart"
    outside = tmp_path / "outside.py"
    outside.write_text("outside")
    directory = run / "design/model"
    directory.mkdir(parents=True)
    (directory / "uart_model.py").symlink_to(outside)
    invoke("model", "--ws", run, "--setup", expected=1)
    assert outside.read_text() == "outside"


def test_added_clean_language_is_unaccepted_until_validate(tmp_path):
    """Report newly created language sources as unaccepted, even without edits."""
    run = tmp_path / "uart"
    invoke("model", "--ws", run, "--setup", "--lang", "python")
    invoke("model", "--ws", run, "--validate")
    invoke("model", "--ws", run, "--setup", "--lang", "c")
    assert json.loads(invoke("model", "--ws", run, "--summary", "--json"))["freshness"] == "STALE"
    invoke("model", "--ws", run, "--validate")
    assert json.loads(invoke("model", "--ws", run, "--summary", "--json"))["freshness"] == "CLEAN"
