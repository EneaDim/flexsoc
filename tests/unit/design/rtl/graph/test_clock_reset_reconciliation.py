"""Verify clock/reset boundary semantics without invoking an EDA simulator."""
from __future__ import annotations

import pytest

from flexsoc.tasks.design.rtl.graph.clock_reset import (
    reconcile_domains, require_consistent_domains,
)


def domain(name, clock, reset=None, polarity="active_low"):
    item = {"name": name, "clock": clock, "period_ns": 10.0}
    if reset:
        item.update(reset=reset, reset_polarity=polarity)
    return item


def port(name, direction="input", role="data"):
    return {"name": name, "direction": direction, "role": role}


def test_multiple_clock_inputs_and_shared_reset_are_consistent():
    domains = [domain("cfg", "cfg_clk_i", "rst_ni"),
               domain("rx", "rx_clk_i", "rst_ni"),
               domain("phy", "phy_clk_i")]
    ports = [port("cfg_clk_i", role="clock-candidate"),
             port("rx_clk_i", role="clock-candidate"),
             port("phy_clk_i", role="clock-candidate"),
             port("rst_ni", role="reset-candidate"),
             port("tx_clk_o", "output", "clock-candidate")]
    assert reconcile_domains(domains, ports) == ()
    require_consistent_domains(domains, ports)


def test_missing_input_clock_and_reset_are_not_assumed():
    domains = [domain("cfg", "cfg_clk_i", "rst_ni")]
    ports = [port("cfg_clk_i", role="clock-candidate"),
             port("rst_ni", role="reset-candidate"),
             port("phy_clk_i", role="clock-candidate"),
             port("phy_rst_ni", role="reset-candidate")]
    codes = {issue.code for issue in reconcile_domains(domains, ports)}
    assert codes == {"UNCONFIGURED_CLOCK", "UNCONFIGURED_RESET"}
    with pytest.raises(ValueError, match="UNCONFIGURED_CLOCK"):
        require_consistent_domains(domains, ports)


def test_output_never_satisfies_configured_clock_or_reset():
    domains = [domain("tx", "tx_clk_o", "rst_o")]
    ports = [port("tx_clk_o", "output", "clock-candidate"),
             port("rst_o", "output", "reset-candidate")]
    assert {x.code for x in reconcile_domains(domains, ports)} == {
        "INVALID_CLOCK_INPUT", "INVALID_RESET_INPUT"}


def test_ambiguous_input_is_reported_not_inferred():
    issues = reconcile_domains([domain("cfg", "clk_i")],
                               [port("clk_i", role="clock-candidate"),
                                port("mystery_i", role="edge-ambiguous")])
    assert len(issues) == 1 and issues[0].code == "AMBIGUOUS_EDGE"


def test_reset_polarity_reconciles_observed_assertion_edge():
    """SDC and TB use the same observed edge, but never invent polarity."""
    ports = [port("oscillator", role="clock-candidate"), port("clear", role="reset-candidate")]
    events = [{"port": "clear", "edge": "posedge", "role": "reset-candidate"}]
    assert not reconcile_domains([domain("main", "oscillator", "clear", "active_high")], ports, events)
    issues = reconcile_domains([domain("main", "oscillator", "clear")], ports, events)
    assert len(issues) == 1 and issues[0].code == "RESET_POLARITY_CONFLICT"
    with pytest.raises(ValueError, match="RESET_POLARITY_CONFLICT"):
        require_consistent_domains([domain("main", "oscillator", "clear")], ports, events)


def test_discover_only_observed_unambiguous_input_bindings():
    """Suggest a shared reset only with proven usage and a single assertion edge."""
    from flexsoc.tasks.design.rtl.graph.clock_reset import discovered_domains

    ports = [port("a", role="clock-candidate"), port("b", role="clock-candidate"),
             dict(port("rst", role="reset-candidate"), reset_sources=["a", "b"]),
             port("forwarded", "output", "clock-candidate"), port("unknown", role="edge-ambiguous")]
    events = [{"port": "rst", "edge": "negedge", "role": "reset-candidate"}]
    candidates = discovered_domains(ports, events)
    assert candidates == tuple({"name": clk, "clock": clk, "reset": "rst", "reset_polarity": "active_low"}
                               for clk in ("a", "b"))
    assert {issue.code for issue in reconcile_domains(list(candidates), ports, events)} == {"AMBIGUOUS_EDGE"}
    assert any(issue.code == "RESET_ASSOCIATION_CONFLICT"
               for issue in reconcile_domains([domain("a", "a")], ports, events))
    events.append(dict(events[0], edge="posedge"))
    assert discovered_domains(ports, events) == tuple({"name": clk, "clock": clk} for clk in ("a", "b"))
