"""Run the actual isolated exploration workflow on the Single Clock example."""
import importlib.util
import json
import shutil

import pytest

from flexsoc.exploration.synthesis import exploration_status
from flexsoc.tasks.core.evidence.store import EvidenceStore
from scripts.run_ip_flow import IPFlowRunner, seed_fixture


@pytest.mark.eda
def test_single_clock_native_exploration(tmp_path):
    """Measure real SYN, STA and vectorless power without overwriting the source workspace."""
    missing = [name for name in ("fx", "slang", "yosys", "sta") if not shutil.which(name)]
    missing += [name for name in ("hjson", "mako", "mistletoe") if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip("native prerequisites missing: " + ", ".join(missing))
    run = tmp_path / "single"
    runner = IPFlowRunner()
    runner.configure(run, "single", period_ns=20.0)
    seed_fixture(run, "single", "design/rtl/csr", "design/rtl/core")
    for args in (("csr", "--validate"), ("csr", "--rtl"), ("rtl", "--validate")):
        runner.run_cli(run, *args)
    for args in (("rtl", "--top"), ("flist", "--run"), ("graph", "--run"),
                 ("graph", "--validate"), ("sdc", "--run"), ("sdc", "--validate")):
        runner.run_cli(run, *args, "--itf", "tlul")
    runner.run_cli(run, "pdk", "--setup", "--name", "sky130")
    runner.run_cli(run, "pdk", "--validate")
    runner.run_cli(run, "syn", "--setup", "--itf", "tlul")
    runner.run_cli(run, "syn", "--validate", "--itf", "tlul")
    before = {p.relative_to(run): EvidenceStore.sha256(p) for p in run.rglob("*") if p.is_file()}
    observed = runner.run_cli(run, "ppa", "--run",
                              "--profile", "area3", "--profile", "delay0", "--require-complete",
                              check=False, capture=True)
    for profile in ("area3", "delay0"):
        for stage in ("syn", "sta", "power_estimate"):
            assert f"PPA / {profile} / {stage}: running" in observed.stderr
    assert "RTL elaboration / Yosys + Slang running" in observed.stderr
    assert "Technology mapping / Yosys + ABC running" in observed.stderr
    assert "Static timing analysis — " in observed.stderr
    assert "Power estimate / OpenSTA running" in observed.stderr
    outputs = list((tmp_path / "single-reports/ppa").iterdir())
    assert len(outputs) == 1
    output = outputs[0]
    result = json.loads((output / "report.json").read_text())
    assert result["interface"] == "tlul"
    assert observed.returncode == exploration_status(result, True)
    assert len(result["trials"]) == 2
    for row in result["trials"]:
        assert row["syn_status"] == "GENERATED" and row["valid"]
        assert row["power_scenarios"]["vectorless"]["valid"]
        assert row["hierarchy"]["root"]["cells"] == row["cells"]
        assert (output / row["result_path"]).is_file()
    assert (output / "index.html").is_file() and (output / "report.json").is_file()
    assert before == {p.relative_to(run): EvidenceStore.sha256(p) for p in run.rglob("*") if p.is_file()}
    assert not (output / "trials/area3/impl").exists()
    # Inspect the existing trial in place; selection cannot regenerate the netlist.
    for row in result["trials"]:
        if row["feasible"]:
            trial = output / "trials" / row["profile"]
            hashes = {p.relative_to(trial): EvidenceStore.sha256(p) for p in trial.rglob("*") if p.is_file()}
            chosen = runner.run_cli(run, "ppa", "--select", row["profile"], "--output", output, capture=True)
            assert chosen.stdout.strip() == str(trial)
            assert hashes == {p.relative_to(trial): EvidenceStore.sha256(p) for p in trial.rglob("*") if p.is_file()}
