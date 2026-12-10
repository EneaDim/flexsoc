"""Review authored RTL sources without running a simulator or manufacturing results."""
import json
from pathlib import Path
import subprocess

from scripts.run_ip_flow import seed_fixture


def test_unrun_rtl_report_has_review_navigation_and_real_sources(tmp_path):
    """The public report lists NOT_RUN scenarios and never invents measurements."""
    run = tmp_path / "demo"
    seed_fixture(run, "single", "design/model", "design/rtl/core", "dv/rtl/functional",
                 name="demo", languages=("python",))
    subprocess.run(["fx", "config", "--init", "--ws", str(run), "--name", "demo",
                    "--version", "1.0.0", "--isolated"], check=True, capture_output=True)
    observed = subprocess.run(["fx", "rtest", "--report", "--all", "--ws", str(run),
                               "--isolated", "--json"], check=True, text=True, capture_output=True)
    report = Path(json.loads(observed.stdout)["html_report"])
    html = report.read_text()
    assert 'data-outcome="NOT_RUN"' in html
    assert "id='case-search'" in html and "id='review-theme'" in html
    assert "Source Browser" in html and "Verification Explorer guide" in html
    assert "demo_core.sv" in html and "equalizer.py" in html
    assert "not historical execution snapshots" in html
    assert not list((run / "dv/rtl/functional/interfaces").rglob("run.json"))
