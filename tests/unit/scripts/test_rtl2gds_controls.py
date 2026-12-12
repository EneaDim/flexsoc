"""Validate authored runner controls and worker limits."""
import pytest
from scripts.run_ip_flow import parse_args


def test_runner_controls(tmp_path):
    """Accept only explicit validated ASIC exploration options."""
    base = ["--flow", "asic", "--itf", "tlul", "--run", str(tmp_path / "run")]
    args = parse_args([*base, "--jobs", "4", "--core-utilization", "40", "--routing-layer-adjustment", "0.15",
                       "--routing-iterations", "50", "--syn-profile", "delay1", "--syn-strategy", "logical"])
    assert args.jobs == 4 and args.routing_iterations == 50 and args.syn_strategy == "logical"
    for flag, value in (("--jobs", "0"), ("--routing-layer-adjustment", "nan"), ("--core-utilization", "100")):
        with pytest.raises(SystemExit):
            parse_args([*base, flag, value])
