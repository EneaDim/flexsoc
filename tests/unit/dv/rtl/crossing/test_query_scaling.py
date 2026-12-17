"""Conservative crossing queries must not repeat proven-impossible work."""
from collections import defaultdict
from dataclasses import replace
from random import Random

from flexsoc.tasks.dv.rtl.cdc.checks import find_crossings as clock_crossings
from flexsoc.tasks.dv.rtl.rdc.checks import find_crossings as reset_crossings, check_reset_reconvergence
from flexsoc.tasks.dv.rtl.crossing.design import Design, Register


def register(name, clock="clk", reset="rst", reads=(), **kwargs):
    """Construct an authored sequential endpoint, not a native EDA result."""
    return Register(name, clock, reset, "posedge", "negedge" if reset else "",
                    "test.sv", 1, frozenset(reads), **kwargs)


def test_clock_fast_path_keeps_unknown_and_opposite_edges(monkeypatch):
    design = Design(inputs={"clk": "clk_i", "rst": "rst_ni"})
    design.registers = {"a": register("a"), "b": register("b", reads=("a",))}
    calls = []
    launch_bits = design.launch_bits

    def observe(endpoint):
        calls.append(endpoint)
        return launch_bits(endpoint)

    monkeypatch.setattr(design, "launch_bits", observe)
    assert clock_crossings(design, {}) == [] and calls == []
    design.registers["b"] = replace(design.registers["b"], edge="negedge")
    observed = clock_crossings(design, {})
    assert [(c.source, c.destination, c.relation) for c in observed] == [("a", "b", "opposite-edge")]
    assert calls == ["a", "b"]
    design.registers["b"] = replace(design.registers["b"], clock="unresolved", edge="posedge")
    assert clock_crossings(design, {})[0].relation == "unresolved"


def test_reset_fast_path_keeps_resetless_synchronous_and_incomplete(monkeypatch):
    design = Design(inputs={"clk": "clk_i", "rst": "rst_ni", "other": "other_ni"})
    design.registers = {
        "a": register("a"),
        "same": register("same", reads=("a",)),
        "resetless": register("resetless", reset="", reads=("a",)),
        "sync": register("sync", reset="", reads=("a",), synchronous_reset="rst", synchronous_reset_edge="negedge"),
    }
    calls = []
    launch_bits = design.launch_bits

    def observe(endpoint):
        calls.append(endpoint)
        return launch_bits(endpoint)

    monkeypatch.setattr(design, "launch_bits", observe)
    observed = reset_crossings(design)
    assert [(c.destination, c.resetless) for c in observed] == [("resetless", True), ("sync", False)]
    assert calls == ["resetless", "sync"]
    # An incomplete receiver may itself launch an unresolved reset crossing.
    # Common-domain pruning is no longer justified for the full design.
    design.registers["incomplete"] = register("incomplete", reset="", reads=("a",), events_complete=False)
    calls.clear()
    observed = reset_crossings(design)
    assert [(c.destination, c.resetless) for c in observed] == [("resetless", True), ("sync", False), ("incomplete", False)]
    assert calls == ["a", "same", "resetless", "sync", "incomplete"]
    calls.clear()
    assert check_reset_reconvergence(design) == [] and calls == []
    # A second resolved asynchronous domain must restore the full search.
    design.registers["other"] = register("other", reset="other", reads=("a",))
    assert any(c.destination == "other" for c in reset_crossings(design))
    assert "same" in calls


def reference_frontier(design, reads):
    """Small exhaustive lane worklist, deliberately without shared-edge pruning."""
    pending, seen, found, inputs = list(reads), set(), defaultdict(set), set()
    while pending:
        signal, bit = pending.pop()
        if not signal or (signal, bit) in seen:
            continue
        seen.add((signal, bit))
        regions = design.register_regions.get(signal)
        if regions is not None:
            for endpoint, written in regions.items():
                if bit is None:
                    found[endpoint].update(written)
                elif bit in written or None in written:
                    found[endpoint].add(bit)
        elif signal in design.registers:
            found[signal].add(bit)
        if signal in design.inputs:
            inputs.add(signal)
        lanes = design.bit_links.get(signal)
        if lanes is None:
            pending.extend((source, None) for source in design.links.get(signal, ()))
        elif bit is None:
            pending.extend(ref for sources in lanes.values() for ref in sources)
        else:
            pending.extend(lanes.get(None, ()))
            pending.extend(lanes.get(bit, ()))
    return dict(found), inputs


def test_frontier_equivalence_on_dense_cyclic_mixed_lane_graphs():
    """Cover exact/opaque lanes, mixed drivers, input roots and cycles."""
    rng = Random(21)
    signals = tuple(f"n{i}" for i in range(12))
    refs = [(signal, lane) for signal in signals for lane in (None, 0, 1, 2)]
    for _ in range(30):
        design = Design(inputs={signals[0]: "port"})
        design.registers = {name: register(name) for name in signals[1:4]}
        design.register_regions[signals[4]] = {signals[1]: {0, 1}, signals[2]: {None}}
        for signal in signals[3:]:
            if rng.randrange(3) == 0:
                design.links[signal].update(rng.sample(signals, 4))
            else:
                for lane in (None, 0, 1, 2):
                    design.bit_links[signal][lane].update(rng.sample(refs, rng.randrange(7)))
        for _ in range(20):
            reads = set(rng.sample(refs, rng.randrange(1, 7)))
            assert design.frontier(reads) == reference_frontier(design, reads)


def test_receiving_groups_share_common_and_identical_reads(monkeypatch):
    rng = Random(23)
    signals = tuple(f"n{i}" for i in range(12))
    refs = [(signal, lane) for signal in signals for lane in (None, 0, 1, 2)]
    for _ in range(30):
        design = Design(inputs={signals[0]: "port"})
        design.registers = {name: register(name) for name in signals[1:4]}
        design.register_regions[signals[4]] = {signals[1]: {0, 1}, signals[2]: {None}}
        for signal in signals[3:]:
            for lane in (None, 0, 1, 2):
                design.bit_links[signal][lane].update(rng.sample(refs, rng.randrange(7)))
        common = set(rng.sample(refs, 4))
        distinct = [set(rng.sample(refs, 3)) for _ in range(4)]
        regions = {None: common, **{lane: distinct[lane % 4] | common for lane in range(32)}}
        design.register_lane_reads[signals[1]] = regions
        expected = defaultdict(set)
        for lane, reads in regions.items():
            expected[frozenset(reference_frontier(design, reads | common)[0])].add(lane)
        original = design.frontier
        calls = []
        def observed(reads):
            calls.append(reads)
            return original(reads)
        monkeypatch.setattr(design, "frontier", observed)
        assert design.receiving_launch_groups(signals[1]) == expected
        assert len(calls) <= 5
