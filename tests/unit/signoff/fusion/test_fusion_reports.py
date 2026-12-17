"""Validate exact native instance correlation without invoking tools."""
import pytest
from flexsoc.tasks.signoff.fusion.fusion import correlate
from flexsoc.tasks.signoff.power import instance_power


def test_fusion_exact_names():
    """Correlate only matched cell instances and retain unmatched identities."""
    timing = {"checks": [{"startpoint": "a", "endpoint": "b", "path_group": "clk", "path_type": "max",
                          "type": "check", "slack": 1e-10, "source_path": [{"instance": "g0"}, {"instance": "g0"},
                                                                              {"instance": "g1"}, {"instance": ""}]}]}
    result = correlate(timing, instance_power("0.1 0.2 0.3 0.6 g0\n"))
    assert result["paths"][0]["matched_instances"] == ["g0"]
    assert result["paths"][0]["unmatched_instances"] == ["g1"]
    assert result["match_percent"] == 50 and result["matched_stage_instances"] == 1
    assert result["unique_matched_power_w"] == 0.6
    with pytest.raises(ValueError, match="matches"):
        correlate(timing, instance_power("0.1 0.2 0.3 0.6 g9\n"))
    with pytest.raises(ValueError, match="conflicting"):
        instance_power("0.1 0.2 0.3 0.6 g0\n0.1 0.2 0.3 0.7 g0\n")


def test_top_hotspots_retain_tie_order():
    timing = {"checks": [{"startpoint": "a", "endpoint": "b", "path_group": "clk", "path_type": "max",
                          "type": "check", "slack": 1e-10, "source_path": [{"instance": "g0"}]}]}
    powers = {f"g{i}": {"total_w": i % 4} for i in reversed(range(100))}
    expected = sorted(powers, key=lambda name: (-powers[name]["total_w"], name))[:10]
    assert [row["instance"] for row in correlate(timing, powers)["hotspots"]] == expected
