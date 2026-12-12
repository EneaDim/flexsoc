"""Verify native path summaries and conservative mapped-net correlation."""
import pytest

from flexsoc.tasks.signoff.sta.sta import mapped_pin_aliases, native_paths


def test_data_path_metrics_and_clock_exclusion():
    """Use native SI times and count intermediate instances only on the data path."""
    check = {"type": "check", "path_type": "max", "path_group": "main", "startpoint": "src/Q",
             "endpoint": "dst/D", "slack": -2e-9, "data_arrival_time": 21e-9,
             "required_time": 19e-9, "source_path": [
                 {"pin": "clkbuf/Y", "instance": "clkbuf"},
                 {"pin": "src/CLK", "instance": "src"},
                 {"pin": "src/Q", "instance": "src", "net": "index_q"},
                 {"pin": "g/A", "instance": "g"}, {"pin": "g/Y", "instance": "g"},
                 {"pin": "dst/D", "instance": "dst", "net": "n"}]}
    path = native_paths({"checks": [check]}, "setup", {"src/Q": ["index_q", "alias"]})[0]
    assert path["arrival_ns"] == pytest.approx(21)
    assert path["required_ns"] == pytest.approx(19)
    assert path["intermediate_instances"] == 1
    assert path["start_net"] == "index_q" and path["end_net"] == "n"
    assert path["start_aliases"] == ["index_q", "alias"] and path["end_aliases"] == []
    del check["source_path"]
    assert "intermediate_instances" not in native_paths({"checks": [check]}, "setup")[0]


def test_mapped_pin_aliases_are_exact_and_bit_aware():
    """Resolve exact scalar connections and retain ambiguity without guessing hierarchy."""
    document = {"modules": {"top": {"netnames": {
        "index_q": {"bits": [11, 12, 13], "hide_name": 0},
        "alias": {"bits": [12], "hide_name": 0},
        "ascending": {"bits": [12, 20], "offset": 4, "upto": 1},
        "$auto": {"bits": [12], "hide_name": 1},
    }, "cells": {"u": {"connections": {"Q": [12], "D": [13], "CLK": [99], "BUS": [11, 12]}}}}}}
    assert mapped_pin_aliases(document, "top") == {
        "u/Q": ["alias", "ascending[5]", "index_q[1]"], "u/D": ["index_q[2]"]}
    assert mapped_pin_aliases(document, "other") == {}
