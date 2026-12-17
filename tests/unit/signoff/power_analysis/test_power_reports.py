"""Validate measured activity and signed per-instance power report parsing."""
import pytest
from flexsoc.tasks.signoff.power import instance_power, power_values


def test_power_annotation():
    """Require positive actual annotation, with no silent missing-metric defaults."""
    row = "Total 1e-4 2e-4 3e-4 6e-4\n"
    assert power_values(row)["total_w"] == 6e-4
    assert power_values(row + "annotated_percent=75.00%\nannotated_pins=3\nunannotated_pins=1\n", activity=True)["annotated_percent"] == 75
    for text in (row, row + "annotated_percent=0%\n"):
        with pytest.raises(ValueError, match="annotate"):
            power_values(text, activity=True)



def test_instance_identity_and_power_validation():
    """Do not discard legal instance names or duplicate power across paths."""
    assert instance_power("0 1e-4 0 1e-4 total\n")["total"]["total_w"] == 1e-4
    with pytest.raises(ValueError, match="invalid instance power"):
        instance_power("0 NaN 0 0 u0\n")
    with pytest.raises(ValueError, match="inconsistent"):
        power_values("Total 1 2 3 6\nannotated_percent=80%\nannotated_pins=3\nunannotated_pins=1\n", activity=True)



def test_signed_instance_power():
    """Retain signed internal model terms, without clipping or hiding bad native data."""
    result = instance_power("-1e-6 2e-6 1e-7 1.1e-6 u0\n-2e-6 1e-6 0 -1e-6 u1\n")
    assert result["u0"]["internal_w"] == -1e-6
    assert result["u1"]["total_w"] == -1e-6
    for row in ("1 -1 0 0 bad", "1 0 -1 0 bad", "1 0 0 -1 bad", "inf 0 0 0 bad"):
        with pytest.raises(ValueError, match="bad"):
            instance_power(row)


def test_instance_power_stream_matches_text(tmp_path):
    from flexsoc.tasks.signoff.power import read_instance_power
    text = "header\n-1e-6 2e-6 1e-7 1.1e-6 u0\n0 0 0 0 u1 with spaces\n"
    path = tmp_path / "power.rpt"
    path.write_text(text)
    assert read_instance_power(path) == instance_power(text)
    path.write_text(text + "0 1 0 1 u0\n")
    with pytest.raises(ValueError, match="conflicting"):
        read_instance_power(path)
