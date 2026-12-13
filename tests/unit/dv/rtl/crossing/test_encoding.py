"""Lossless, bounded-size technical and review JSON encoding."""
import json
from copy import deepcopy

import pytest

from flexsoc.tasks.dv.rtl.crossing.encoding import pack_document, unpack_document, write_document
from flexsoc.tasks.dv.rtl.crossing.records import decode_summary
from flexsoc.tasks.dv.rtl.crossing.review import unpack_ledger


def location(index):
    return {"file": "real.sv", "line": index + 1, "signal": f"top.q{index}",
            "role": "register_assignment", "column": 3, "end_column": None, "end_line": None}


def test_shared_coordinates_and_order(tmp_path):
    """Keep exact associations, missing fields, ordering and duplicates."""
    locations = [location(i) for i in range(500)]
    legacy = {"file": "old.sv", "line": 3}
    controls = [f"top.control{i}" for i in range(100)]
    findings = [{"finding_id": str(i), "control_registers": list(controls),
                 "rtl_trace": {"kind": "ASSOCIATED_LOCATIONS", "path": [str(i)],
                               "locations": [*locations[:i], *locations[i+1:], legacy, locations[0]]}}
                for i in range(100)]
    data = {"details": {"checks": [{"id": "RDC-015", "findings": findings}]},
            "review": {"targets": [{"key": str(i), "rtl_trace": row["rtl_trace"]}
                                   for i, row in enumerate(findings)], "history": []}}
    original = deepcopy(data)
    packed = pack_document(data)
    raw = json.dumps(packed).encode()
    assert len(raw) < len(json.dumps(data).encode()) / 30
    assert data == original
    decoded = decode_summary(raw)
    assert decoded == original
    rows = decoded["details"]["checks"][0]["findings"]
    assert rows[0]["rtl_trace"] is decoded["review"]["targets"][0]["rtl_trace"]
    assert rows[0]["control_registers"] is rows[1]["control_registers"]
    path = tmp_path / "summary.json"
    write_document(path, data)
    assert decode_summary(path.read_bytes()) == original
    assert not list(tmp_path.glob(".crossing-*"))


@pytest.mark.parametrize("corruption", ("trace", "set", "run", "inventory", "version"))
def test_invalid_references(corruption):
    """Even a newly sealed malformed reference must not silently lose data."""
    item = {"control_inputs": ["reset"], "rtl_trace": {"locations": [location(i) for i in range(4)]}}
    packed = json.loads(json.dumps(pack_document({"checks": [{"findings": [item]}]})))
    tables = packed["references"]
    if corruption == "trace":
        packed["checks"][0]["findings"][0]["rtl_trace"] = -1
    elif corruption == "set":
        tables["traces"][0]["locations"] = True
    elif corruption == "run":
        tables["location_sets"][0][0] = [0, 1000000000]
    elif corruption == "inventory":
        packed["checks"][0]["findings"][0]["control_inputs"] = 9
    else:
        packed["encoding"] = "unknown"
    with pytest.raises(ValueError):
        unpack_document(packed)


def test_historical_review_trace_table():
    """Version 2 historical review records remain readable without rewriting."""
    trace = {"locations": [{"file": "old.sv", "line": 5}]}
    ledger = {"schema": 2, "traces": [trace], "events": [{"observations": [{"rtl_trace_index": 0}]}]}
    assert unpack_ledger(ledger) == [{"observations": [{"rtl_trace": trace}]}]


def test_batched_lane_witnesses_keep_first_route_and_missing_sources():
    """Multiple launch lanes, cycles and equal-length branches keep their witnesses."""
    from flexsoc.tasks.dv.rtl.crossing.design import Design, Register

    design = Design()
    design.registers["dst"] = Register("dst", "clk", "rst", "posedge", "negedge", "a.sv", 1, frozenset())
    design.register_reads["dst"] = {("a", 0), ("b", 0)}
    design.bit_links["a"] = {0: {("q", 0), ("b", 0)}}
    design.bit_links["b"] = {0: {("a", 0), ("q", 1)}}
    design.register_regions["q"] = {"q0": {0}, "q1": {1}}
    assert design.dependency_paths({"q0", "q1", "missing"}, "dst") == {
        "q0": ["q0", "a", "dst"], "q1": ["q1", "b", "dst"], "missing": []}
    assert design.dependency_path("q0", "dst") == ["q0", "a", "dst"]
