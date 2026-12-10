"""Verify actual recorded L1 trace and read-only views through the public CLI."""
from tests.support.cli import CLIClient


def test_trace_recorded_result(common):
    """The actual executed test is covered and inspecting the report does not modify it."""
    cli = CLIClient()
    args = ("--ws", common, "--level", "L1", "--isolated", "--json")
    report = common / ".flexsoc/trace/summary.json"
    before = (report.read_bytes(), report.stat().st_mtime_ns)
    for action in ("--summary", "--show"):
        result = cli.execute("trace", action, *args).require().json()
        assert result["model_covered"] == 1
        assert result["freshness"] == "CLEAN"
    assert before == (report.read_bytes(), report.stat().st_mtime_ns)
