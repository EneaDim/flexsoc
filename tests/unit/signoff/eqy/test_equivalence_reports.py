"""Check real timeout semantics and partial native proof inventory parsing."""
import shutil
import subprocess
import pytest


def test_native_eqy_wall_clock_wrapper():
    """Verify GNU timeout's actual exit code using a real sleeping child."""
    import sys
    if not shutil.which("timeout"):
        pytest.skip("GNU timeout unavailable")
    completed = subprocess.run(["timeout", "--kill-after=1s", "0.1s", sys.executable,
                                "-c", "import time; time.sleep(10)"], check=False)
    assert completed.returncode == 124



def test_eqy_partial_partition_inventory(tmp_path):
    """Count never-started partitions and distinguish counterexamples from incomplete proofs."""
    from flexsoc.tasks.signoff.eqy.eqy import proof_qor
    (tmp_path / "partition.list").write_text("demo demo.a : a\ndemo demo.b : b\ndemo demo.c : c\n")
    for name, state in (("a", "PASS"), ("b", "TIMEOUT")):
        path = tmp_path / f"strategies/demo.{name}/induction/status"
        path.parent.mkdir(parents=True)
        path.write_text(state + "\n")
    result = proof_qor(tmp_path)
    assert result["partitions"] == 3 and result["proven_partitions"] == 1
    assert result["failed_partitions"] == 0 and result["unproven_partitions"] == 2
    assert result["partition_statuses"]["demo.c"] == "NOT_RECORDED"
    assert proof_qor(tmp_path / "missing")["partitions"] is None
