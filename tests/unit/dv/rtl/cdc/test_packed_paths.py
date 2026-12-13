"""Exercise authored semantic structures for packed wiring and clock checks."""
import pytest

from flexsoc.tasks.dv.rtl.cdc.checks import run_checks
from flexsoc.tasks.dv.rtl.crossing.design import DataWrite, Design, Register
from flexsoc.tasks.dv.rtl.crossing.structural import load_design


def named(symbol, type_name="logic"):
    """Construct an authored Slang-shaped symbol reference."""
    return {"kind": "NamedValue", "symbol": symbol, "type": type_name}


def integer(value):
    """Construct an authored decimal constant used by static selections."""
    return {"kind": "IntegerLiteral", "type": "int", "value": str(value), "constant": str(value)}


def select(symbol, index, type_name="logic[1:0]"):
    """Select a packed bit using a constant or dynamic index expression."""
    return {"kind": "ElementSelect", "type": "logic", "value": named(symbol, type_name),
            "selector": integer(index) if isinstance(index, int) else index}


def span(symbol, left, right, type_name="logic[3:0]", selection="Simple"):
    """Construct an elaborated simple or indexed packed part selection."""
    width = abs(left - right) + 1 if selection == "Simple" else right
    return {"kind": "RangeSelect", "type": f"logic[{width - 1}:0]", "selectionKind": selection,
            "value": named(symbol, type_name), "left": integer(left), "right": integer(right)}


def concat(*parts):
    """Construct a concatenation of explicitly scalar operands."""
    return {"kind": "Concatenation", "type": f"logic[{len(parts)-1}:0]", "operands": list(parts)}


def variable(symbol, type_name="logic"):
    """Declare a signal in an authored elaborated scope."""
    return {"kind": "Variable", "name": symbol, "addr": symbol, "type": type_name}


def port(symbol, direction="In", type_name="logic"):
    """Declare a port linked to its internal symbol."""
    return {"kind": "Port", "name": symbol, "direction": direction, "type": type_name,
            "internalSymbol": symbol}


def assignment(left, right):
    """Build an authored assignment expression."""
    return {"kind": "Assignment", "left": left, "right": right}


def process(clock, stmt, line=1, edge="PosEdge"):
    """Wrap an assignment or statement in an edge-triggered process."""
    return {"kind": "ProceduralBlock", "procedureKind": "AlwaysFF", "source_file": "top.sv",
            "source_line": line, "body": {"kind": "Timed", "timing": {
                "kind": "SignalEvent", "edge": edge, "expr": named(clock)}, "stmt": stmt}}


def wire(left, right):
    """Build an authored continuous assignment."""
    return {"kind": "ContinuousAssign", "assignment": assignment(left, right)}


def design_from(*members):
    """Load a minimal authored AST rather than pretending to invoke Slang."""
    ast = {"design": {"members": [{"kind": "Instance", "name": "top", "body": {"members": list(members)}}]}}
    return load_design(ast, "top")


def checks(design, config=None, ports=None):
    """Index the public CDC check results by stable identifier."""
    return {item["id"]: item for item in run_checks(design, config or {}, ports)["checks"]}


@pytest.mark.parametrize("type_name,first,second", [("logic[1:0]", 1, 0), ("logic[0:1]", 0, 1)])
def test_concatenation_respects_packed_direction(type_name, first, second):
    """A selected wire bit must not inherit the unrelated bit's clock domain."""
    design = design_from(port("clk_a"), port("clk_b"), variable("a"), variable("b"),
                         variable("bus", type_name), variable("same"), variable("cross"),
                         process("clk_a", assignment(named("a"), integer(0))),
                         process("clk_b", assignment(named("b"), integer(0))),
                         wire(named("bus", type_name), concat(named("a"), named("b"))),
                         process("clk_a", assignment(named("same"), select("bus", first, type_name))),
                         process("clk_a", assignment(named("cross"), select("bus", second, type_name))))
    assert set(design.launch_bits("same")) == {"a"}
    assert set(design.launch_bits("cross")) == {"b"}
    assert not design.has_combination("bus")
    observed = checks(design)["CDC-004"]["findings"]
    assert [(item["source"]["name"], item["destination"]["name"]) for item in observed] == [("top.b", "top.cross")]


def test_static_part_select_and_indexed_select():
    """Map simple and indexed part selects by their actual packed positions."""
    typ = "logic[3:0]"
    design = design_from(port("a"), port("b"), variable("launch", typ), variable("mid", typ),
                         variable("dst", "logic[1:0]"), variable("dst2", "logic[1:0]"),
                         process("a", assignment(named("launch", typ), integer(0))),
                         wire(span("mid", 3, 2), span("launch", 1, 0)),
                         wire(span("mid", 1, 0), span("launch", 3, 2)),
                         process("b", assignment(named("dst", "logic[1:0]"), span("mid", 2, 2, selection="IndexedUp"))),
                         process("b", assignment(named("dst2", "logic[1:0]"), span("mid", 1, 2, selection="IndexedDown"))))
    assert design.launch_bits("dst") == {"launch": {0, 1}}
    assert design.launch_bits("dst2") == {"launch": {2, 3}}
    assert all(item["launch_width"] == 2 for item in checks(design)["CDC-004"]["findings"])


def test_hierarchical_packed_port_binding():
    """Preserve bit ordering through elaborated child input/output bindings."""
    typ = "logic[1:0]"
    child = {"kind": "Instance", "name": "u", "body": {"members": [
        port("child_in", type_name=typ), port("child_out", "Out", typ),
        wire(named("child_out", typ), named("child_in", typ))]}, "connections": [
        {"port": {"name": "child_in"}, "expr": concat(named("q_a"), named("q_b"))},
        {"port": {"name": "child_out"}, "expr": assignment(concat(named("high"), named("low")), {"kind": "EmptyArgument"})}]}
    design = design_from(port("a"), port("b"), variable("q_a"), variable("q_b"),
                         variable("high"), variable("low"), variable("hi_dst"), variable("lo_dst"),
                         process("a", assignment(named("q_a"), integer(0))),
                         process("b", assignment(named("q_b"), integer(0))), child,
                         process("a", assignment(named("hi_dst"), named("high"))),
                         process("a", assignment(named("lo_dst"), named("low"))))
    assert set(design.launch_bits("hi_dst")) == {"q_a"}
    assert set(design.launch_bits("lo_dst")) == {"q_b"}
    assert len(checks(design)["CDC-004"]["findings"]) == 1


def test_separate_sequential_writers_and_dynamic_selection():
    """Retain both sequential writers and widen only unresolved bit selections."""
    design = design_from(port("a"), port("b"), port("index"), variable("vec", "logic[1:0]"),
                         variable("same"), variable("cross"), variable("unknown"),
                         process("a", assignment(select("vec", 0), integer(0)), line=10),
                         process("b", assignment(select("vec", 1), integer(0)), line=20),
                         process("a", assignment(named("same"), select("vec", 0))),
                         process("a", assignment(named("cross"), select("vec", 1))),
                         process("a", assignment(named("unknown"), select("vec", named("index")))))
    assert design.launch_bits("same") == {"vec": {0}}
    assert design.launch_bits("cross") == {"vec@2": {1}}
    assert design.launch_bits("unknown") == {"vec": {0}, "vec@2": {1}}
    observed = checks(design)["CDC-004"]["findings"]
    assert {item["destination"]["name"] for item in observed} == {"top.cross", "top.unknown"}
    assert {item["source"]["line"] for item in observed} == {20}
    assert any("Multiple sequential processes" in limitation for limitation in design.limitations)
    assert any("Opaque or whole-signal" in limitation for limitation in design.limitations)


def test_overlapping_sequential_writers_are_not_silently_discarded():
    """An overlapping static lane preserves each observed driver and its clock."""
    design = design_from(port("a"), port("b"), variable("vec", "logic[1:0]"), variable("dst"),
                         process("a", assignment(select("vec", 0), integer(0)), line=10),
                         process("b", assignment(select("vec", 0), integer(1)), line=20),
                         process("a", assignment(named("dst"), select("vec", 0))))
    assert design.launch_bits("dst") == {"vec": {0}, "vec@2": {0}}
    assert len(checks(design)["CDC-004"]["findings"]) == 1
    assert any("Multiple sequential processes" in limitation for limitation in design.limitations)


def test_case_default_and_dynamic_lvalue_dependencies():
    """Retain the default case and the clock domain of a dynamic write index."""
    case = {"kind": "Case", "expr": named("selector"), "items": [],
            "defaultCase": assignment(named("dst"), named("foreign"))}
    design = design_from(port("a"), port("b"), variable("selector"), variable("foreign"),
                         variable("dst"), variable("vec", "logic[1:0]"),
                         process("a", assignment(named("selector"), integer(0))),
                         process("b", assignment(named("foreign"), integer(0))),
                         process("a", case),
                         process("a", assignment(select("vec", named("foreign")), integer(0))))
    assert set(design.launch_bits("dst")) == {"selector", "foreign"}
    assert set(design.launch_bits("vec")) == {"foreign"}
    assert set(design.control_frontier("vec")[0]) == {"foreign"}


def test_timed_crossings_do_not_trigger_async_synchronizer_checks():
    """Separate synchronous intent and opposite-edge paths from async candidates."""
    design = design_from(port("a"), port("b"), variable("q"), variable("sync"), variable("opposite"),
                         process("a", assignment(named("q"), integer(0))),
                         process("b", assignment(named("sync"), named("q"))),
                         process("a", assignment(named("opposite"), named("q")), edge="NegEdge"))
    config = {"clock_relationships": [{"clocks": ["a", "b"], "relation": "synchronous"}]}
    observed = checks(design, config)
    assert {item["relation"] for item in observed["CDC-004"]["findings"]} == {"synchronous", "opposite-edge"}
    assert not observed["CDC-005"]["findings"]
    assert checks(design)["CDC-005"]["findings"]


def test_split_bus_coherency_and_single_lane():
    """Distinguish a single observed launch bit from independently captured bus lanes."""
    typ = "logic[3:0]"
    members = [port("a"), port("b"), variable("bus", typ), variable("low"), variable("high"),
               process("a", assignment(named("bus", typ), integer(0))),
               process("b", assignment(named("low"), select("bus", 0, typ)))]
    single = checks(design_from(*members))
    assert single["CDC-004"]["findings"][0]["launch_width"] == 1
    assert not single["CDC-009"]["findings"]
    split = checks(design_from(*members, process("b", assignment(named("high"), select("bus", 3, typ)))))
    group = split["CDC-009"]["findings"][0]
    assert group["launch_width"] == 2 and group["launch_bits"] == [0, 3]
    assert len(split["CDC-010"]["findings"]) == 2
    assert all(not item["control_candidates"] for item in split["CDC-010"]["findings"])


def test_multiple_scalar_launch_signals_form_a_receiving_word():
    """Recognize a receiving word assembled from independent scalar launch signals."""
    design = design_from(port("a"), port("b"), variable("x"), variable("y"), variable("dst", "logic[1:0]"),
                         process("a", assignment(named("x"), integer(0))),
                         process("a", assignment(named("y"), integer(0))),
                         process("b", assignment(named("dst", "logic[1:0]"), concat(named("x"), named("y")))))
    item = checks(design)["CDC-009"]["findings"][0]
    assert item["launch_width"] == 2
    assert set(item["sources"]) == {"top.x", "top.y"}


@pytest.mark.parametrize("shift,expected", [(1, True), (2, False)])
def test_registered_gray_candidate(shift, expected):
    """Recognize an exact XOR/shift encoding without inferring one-bit transitions."""
    typ = "logic[3:0]"
    expression = {"kind": "BinaryOp", "type": typ, "op": "BinaryXor", "left": named("binary", typ),
                  "right": {"kind": "BinaryOp", "type": typ, "op": "LogicalShiftRight",
                            "left": named("binary", typ), "right": integer(shift)}}
    design = design_from(port("a"), port("b"), variable("binary", typ), variable("gray", typ), variable("dst", typ),
                         process("a", assignment(named("binary", typ), integer(0))),
                         process("a", assignment(named("gray", typ), expression)),
                         process("b", assignment(named("dst", typ), named("gray", typ))))
    items = checks(design)["CDC-015"]["findings"]
    assert bool(items) is expected
    if expected:
        assert items[0]["status"] == "REVIEW" and "one-bit transitions" in items[0]["obligation"]


def test_handshake_candidate_requires_both_direct_control_chains():
    """Report an observed bidirectional candidate, then reject a tapped first stage."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b"}, types={"data": "logic[7:0]"})
    for name, clock, reads, scalar, direct in (
        ("req", "a", (), True, ""), ("req1", "b", ("req",), True, "req"),
        ("req2", "b", ("req1",), True, "req1"), ("ack", "b", (), True, ""),
        ("ack1", "a", ("ack",), True, "ack"), ("ack2", "a", ("ack1",), True, "ack1"),
        ("data", "a", ("ack2",), False, ""), ("dst", "b", ("data", "req2"), False, ""),
    ):
        design.registers[name] = Register(name, clock, "", "posedge", "", "top.sv", 1, frozenset(reads), scalar, direct)
    design.register_controls["dst"] = {("req2", None)}
    design.register_controls["data"] = {("ack2", None)}
    design.register_writes["dst"] = [DataWrite(frozenset({("data", None)}), (), frozenset({("req2", None)}))]
    design.register_writes["data"] = [DataWrite(frozenset({("input_data", None)}), (), frozenset({("ack2", None)}))]
    result = checks(design)
    candidate = result["CDC-014"]["findings"][0]
    assert candidate["forward_controls"] == ["req2"] and candidate["return_controls"] == ["ack2"]
    assert candidate["status"] == "REVIEW" and candidate["obligation"]
    design.outputs.add("req1")
    result = checks(design)
    assert not result["CDC-014"]["findings"]
    assert result["CDC-006"]["findings"]
    assert result["CDC-010"]["findings"][0]["control_candidates"] == []


def test_stream_intent_checks_observed_boundary_without_inventing_external_domains():
    """Report incomplete or contradictory Graph frontiers for declared stream pins."""
    config = {"clock_domains": [{"clock": "a"}], "verification_interfaces": {
        "stream": {"clock": "a", "direction": "input", "valid": "valid", "fields": {"data": "data"}}}}
    ports = ({"name": "a", "direction": "input", "role": "clock-candidate"},
             {"name": "valid", "direction": "input", "io_clock_complete": True, "io_clock_sources": ["a"]},
             {"name": "data", "direction": "input", "io_clock_complete": True, "io_clock_sources": ["b"]})
    design = Design()
    observed = checks(design, config, ports)["CDC-018"]["findings"]
    assert len(observed) == 1 and observed[0]["port"] == "data"
    assert observed[0]["expected_clock"] == "a" and observed[0]["observed_clocks"] == ["b"]
    assert checks(design, config, None)["CDC-018"]["status"] == "NOT_RUN"


def test_fifo_candidate_requires_reciprocal_direct_gray_chains():
    """Require both pointer directions and reject an observed first-stage tap."""
    typ = "logic[3:0]"
    design = Design(inputs={"a": "clk_a", "b": "clk_b"})
    for name, clock, reads, direct in (
        ("ba", "a", (), ""), ("ga", "a", ("ba",), ""),
        ("ga1", "b", ("ga",), "ga"), ("ga2", "b", ("ga1",), "ga1"),
        ("bb", "b", (), ""), ("gb", "b", ("bb",), ""),
        ("gb1", "a", ("gb",), "gb"), ("gb2", "a", ("gb1",), "gb1"),
    ):
        design.registers[name] = Register(name, clock, "", "posedge", "", "top.sv", 1,
                                          frozenset(reads), False, direct)
        design.types[name] = typ
    design.gray_encodings.update(ga="ba", gb="bb")
    observed = checks(design)["CDC-016"]
    assert observed["coverage"] == "PARTIAL"
    assert len(observed["findings"]) == 1
    item = observed["findings"][0]
    assert item["status"] == "REVIEW" and item["pointer_width"] == 4
    assert item["forward_chain"] == ["ga", "ga1", "ga2"]
    assert item["reverse_chain"] == ["gb", "gb1", "gb2"]
    assert "storage" in item["obligation"]
    design.outputs.add("ga1")
    assert not checks(design)["CDC-016"]["findings"]
    design.outputs.clear()
    del design.gray_encodings["gb"]
    assert not checks(design)["CDC-016"]["findings"]


def test_literal_static_intent_is_review_not_crossing_suppression():
    """Check static reference consistency without executing Tcl or hiding paths."""
    from flexsoc.tasks.dv.rtl.cdc.checks import parse_static_intent

    text = ("# Static input assumptions\naccellera_cdc::set_module -name top\n"
            "accellera_cdc::set_port -name data -direction input \\\n"
            "  -cdc_static {clk_a clk_b}\n")
    intent = parse_static_intent(text, "top")
    assert intent == {"data": ("clk_a", "clk_b")}
    design = design_from(port("clk_a"), port("clk_b"), port("data"), variable("q"), variable("r"),
                         process("clk_a", assignment(named("q"), named("data"))),
                         process("clk_b", assignment(named("r"), named("q"))))
    config = {"clock_domains": [{"clock": "clk_a"}, {"clock": "clk_b"}]}
    plain = checks(design, config)
    observed = {c["id"]: c for c in run_checks(design, config, static_intent=intent)["checks"]}
    assert observed["CDC-004"]["findings"] == plain["CDC-004"]["findings"]
    item = observed["CDC-017"]["findings"][0]
    assert item["status"] == "REVIEW" and item["receivers"] == ["top.q"]
    assert item["obligation"]
    result = run_checks(design, config, static_intent={"absent": ("missing",)})
    assert result["technical_status"] == "FAIL"
    assert next(c for c in result["checks"] if c["id"] == "CDC-017")["status"] == "FAIL"


@pytest.mark.parametrize("text", [
    "accellera_cdc::set_module -name wrong",
    "accellera_cdc::set_module -name top\nexec touch forbidden",
    "accellera_cdc::set_module -name top\naccellera_cdc::set_port -name data -direction input -cdc_static $clock",
    "accellera_cdc::set_module -name top\naccellera_cdc::set_port -name data -direction input -cdc_static {clk clk}",
    "accellera_cdc::set_module -name top\naccellera_cdc::set_port -name data -direction input -cdc_static clk\naccellera_cdc::set_port -name data -direction input -cdc_static clk",
])
def test_static_intent_rejects_unsupported_or_duplicate_declarations(text):
    """Refuse ambiguous or executable collateral rather than partially accepting it."""
    from flexsoc.tasks.dv.rtl.cdc.checks import parse_static_intent

    with pytest.raises(ValueError):
        parse_static_intent(text, "top")


def test_nested_typedef_struct_members_and_array_lanes():
    """Use Slang's serialized typedef and field layout, not field-name heuristics."""
    inner = "100 inner_t"
    outer = "101 outer_t"
    members = [port("a"), port("b"), variable("qa"), variable("qb"),
               {"kind": "TypeAlias", "addr": 100, "target": "struct packed{logic x;logic y;}s$1"},
               {"kind": "TypeAlias", "addr": 101, "target": f"struct packed{{logic z;{inner} inner;}}s$2"},
               variable("record", outer), variable("same"), variable("cross"),
               process("a", assignment(named("qa"), integer(0))),
               process("b", assignment(named("qb"), integer(0)))]

    def member(value, field, typ="logic"):
        """Represent a Slang field access with its elaborated member identity."""
        return {"kind": "MemberAccess", "member": f"500 {field}", "type": typ, "value": value}

    nested = member(named("record", outer), "inner", inner)
    members += [wire(member(nested, "x"), named("qa")), wire(member(nested, "y"), named("qb")),
                process("a", assignment(named("same"), member(nested, "x"))),
                process("a", assignment(named("cross"), member(nested, "y")))]
    design = design_from(*members)
    assert design.launch_bits("same") == {"qa": {None}}
    assert design.launch_bits("cross") == {"qb": {None}}
    assert [(f["source"]["name"], f["destination"]["name"]) for f in checks(design)["CDC-004"]["findings"]] == [("top.qb", "top.cross")]
    assert not any("Opaque or whole-signal expression" in item for item in design.limitations)


@pytest.mark.parametrize("typ,first,second", [("logic[1:0][1:0]", 1, 0), ("logic[1:0]$[0:1]", 0, 1)])
def test_fixed_array_selection_and_dynamic_fallback(typ, first, second):
    """Separate fixed element lanes and widen only unresolved selectors."""
    def element(index):
        """Select an entire two-bit element in its declared array order."""
        return {"kind": "ElementSelect", "type": "logic[1:0]", "value": named("arr", typ),
                "selector": integer(index) if isinstance(index, int) else index}

    design = design_from(port("a"), port("b"), port("index"), variable("arr", typ),
                         variable("x", "logic[1:0]"), variable("y", "logic[1:0]"),
                         variable("same", "logic[1:0]"), variable("cross", "logic[1:0]"), variable("dynamic", "logic[1:0]"),
                         process("a", assignment(named("x", "logic[1:0]"), integer(0))),
                         process("b", assignment(named("y", "logic[1:0]"), integer(0))),
                         wire(element(first), named("x", "logic[1:0]")), wire(element(second), named("y", "logic[1:0]")),
                         process("a", assignment(named("same", "logic[1:0]"), element(first))),
                         process("a", assignment(named("cross", "logic[1:0]"), element(second))),
                         process("a", assignment(named("dynamic", "logic[1:0]"), element(named("index")))))
    assert design.launch_bits("same") == {"x": {0, 1}}
    assert design.launch_bits("cross") == {"y": {0, 1}}
    assert set(design.launch_bits("dynamic")) == {"x", "y"}
    assert design.limitations


def test_constant_inactive_branch_has_no_crossing():
    """An elaborated constant-false guard is not a live data path."""
    stmt = {"kind": "Conditional", "conditions": [{"expr": integer(0)}],
            "ifTrue": assignment(named("out"), named("qb")),
            "ifFalse": assignment(named("out"), named("qa"))}
    design = design_from(port("a"), port("b"), variable("qa"), variable("qb"), variable("out"),
                         process("a", assignment(named("qa"), integer(0))),
                         process("b", assignment(named("qb"), integer(0))), process("a", stmt))
    assert set(design.launch_bits("out")) == {"qa"}
    assert not checks(design)["CDC-004"]["findings"]


def test_function_external_read_reaches_call_site():
    """Retain global register dependencies even when a call has no arguments."""
    function = {"kind": "Subroutine", "addr": "fn", "subroutineKind": "Function",
                "arguments": [], "members": [], "body": {"kind": "Return", "expr": named("qb")}}
    call = {"kind": "Call", "subroutine": "fn", "arguments": [], "type": "logic"}
    design = design_from(port("a"), port("b"), variable("qb"), variable("sink"), function,
                         process("b", assignment(named("qb"), integer(0))), process("a", assignment(named("sink"), call)))
    assert design.launch_bits("sink") == {"qb": {None}}
    assert checks(design)["CDC-004"]["findings"]
    assert design.limitations


def test_fifo_storage_requires_matching_pointer_indexed_read_and_write():
    """Differentiate reciprocal counters from a pointer-indexed storage candidate."""
    typ = "logic[3:0]"
    memory_type = "logic[7:0]$[0:15]"
    def gray(signal):
        """Construct an explicit binary-to-Gray expression."""
        return {"kind": "BinaryOp", "type": typ, "op": "BinaryXor", "left": named(signal, typ),
                "right": {"kind": "BinaryOp", "type": typ, "op": "LogicalShiftRight",
                          "left": named(signal, typ), "right": integer(1)}}
    def access(pointer):
        """Construct a dynamically indexed unpacked memory element."""
        return {"kind": "ElementSelect", "type": "logic[7:0]", "value": named("mem", memory_type),
                "selector": named(pointer, typ)}
    members = [port("a"), port("b"), port("d", type_name="logic[7:0]"),
               *(variable(n, typ) for n in ("ba", "bb", "ga", "gb", "ga1", "ga2", "gb1", "gb2")),
               variable("mem", memory_type), variable("out", "logic[7:0]"), variable("unrelated", typ),
               process("a", [assignment(named("ba", typ), integer(0)), assignment(named("ga", typ), gray("ba")),
                             assignment(named("gb1", typ), named("gb", typ)), assignment(named("gb2", typ), named("gb1", typ)),
                             assignment(access("ba"), named("d", "logic[7:0]"))]),
               process("b", [assignment(named("bb", typ), integer(0)), assignment(named("gb", typ), gray("bb")),
                             assignment(named("ga1", typ), named("ga", typ)), assignment(named("ga2", typ), named("ga1", typ)),
                             assignment(named("unrelated", typ), integer(0))])]
    for pointer, expected in (("bb", "DUAL_CLOCK_STORAGE_CANDIDATE"), ("unrelated", "RECIPROCAL_GRAY_ONLY")):
        design = design_from(*members, process("b", assignment(named("out", "logic[7:0]"), access(pointer))))
        item = checks(design)["CDC-016"]["findings"][0]
        assert item["classification"] == expected and item["status"] == "REVIEW"
        assert bool(item["storage"]) is (pointer == "bb")
        if pointer == "bb":
            assert item["storage"][0] == {"memory": "top.mem", "writer": "top.mem", "reader": "top.out",
                                          "write_pointer": "top.ba", "read_pointer": "top.bb"}


def test_fifo_candidate_correlates_opaque_pointer_and_combinational_read():
    """Storage evidence may identify a candidate without calling an opaque encoder Gray."""
    from flexsoc.tasks.dv.rtl.cdc.checks import run_checks
    typ, memory_type = "logic[3:0]", "logic[7:0]$[0:15]"

    def encode(pointer):
        """A deliberately non-Gray expression with one local pointer dependency."""
        return {"kind": "BinaryOp", "type": typ, "op": "Add", "left": named(pointer, typ), "right": integer(1)}

    def access(pointer):
        """A dynamic storage element with its actual address dependency."""
        return {"kind": "ElementSelect", "type": "logic[7:0]", "value": named("mem", memory_type),
                "selector": named(pointer, typ)}

    members = [port("a"), port("b"), port("d", type_name="logic[7:0]"),
               *(variable(n, typ) for n in ("ba", "bb", "ga", "gb", "ga1", "ga2", "gb1", "gb2", "other")),
               variable("mem", memory_type), variable("read_data", "logic[7:0]"), variable("out", "logic[7:0]"),
               process("a", [assignment(named("ba", typ), integer(0)), assignment(named("ga", typ), encode("ba")),
                             assignment(named("gb1", typ), named("gb", typ)), assignment(named("gb2", typ), named("gb1", typ)),
                             assignment(access("ba"), named("d", "logic[7:0]"))]),
               process("b", [assignment(named("bb", typ), integer(0)), assignment(named("gb", typ), encode("bb")),
                             assignment(named("ga1", typ), named("ga", typ)), assignment(named("ga2", typ), named("ga1", typ)),
                             assignment(named("other", typ), integer(0)), assignment(named("out", "logic[7:0]"), named("read_data", "logic[7:0]"))])]
    design = design_from(*members, wire(named("read_data", "logic[7:0]"), access("bb")))
    result = run_checks(design, {})
    records = {c["id"]: c for c in result["checks"]}
    item, = records["CDC-016"]["findings"]
    assert item["classification"] == "DUAL_CLOCK_STORAGE_CANDIDATE" and not item["encoding_recognized"]
    assert not records["CDC-015"]["findings"]
    assert result["protection_counts"] == {"FIFO_POINTER_CANDIDATE": 2, "FIFO_STORAGE_CANDIDATE": 1}
    assert result["assessment_counts"] == {"PASS": 0, "FAIL": 0, "REVIEW": 3}
    assert not checks(design_from(*members, wire(named("read_data", "logic[7:0]"), access("other"))))["CDC-016"]["findings"]


def test_source_trace_cdc_and_rdc_ranges_and_association():
    """Retain exact statement ranges, a wire witness and honest missing positions."""
    from flexsoc.tasks.dv.rtl.rdc.checks import run_checks as run_rdc

    def located(node, first, last=None):
        """Attach synthetic AST source positions for this unit-only fixture."""
        node.update(source_file_start="rtl/probe.sv", source_file_end="rtl/probe.sv",
                    source_line_start=first, source_line_end=last or first,
                    source_column_start=3, source_column_end=15)
        return node

    launch = process("ca", located(assignment(named("q"), named("d")), 6, 7), 5)
    located(launch["body"], 5, 8)
    capture = process("cb", located(assignment(named("meta"), named("bridge")), 12), 11)
    located(capture["body"], 11, 13)
    second = process("cb", located(assignment(named("sync"), named("meta")), 16), 15)
    bridge = wire(named("bridge"), named("q"))
    located(bridge["assignment"], 9)
    design = design_from(port("ca"), port("cb"), port("d"), variable("q"), variable("bridge"),
                         variable("meta"), variable("sync"), launch, bridge, capture, second)
    cfg = {"clock_domains": [{"clock": "ca"}, {"clock": "cb"}]}
    result = run_checks(design, cfg)
    cdc = next(c for c in result["checks"] if c["id"] == "CDC-004")["findings"][0]
    assert cdc["crossing_id"] == "CDC-X001"
    assert cdc["rtl_trace"]["path"] == ["top.q", "top.bridge", "top.meta"]
    assert cdc["rtl_trace"]["protection_paths"] == [["top.meta", "top.sync"]]
    assert any(ref["role"] == "process_body" and ref["line"] == 5 and ref["end_line"] == 8
               for ref in cdc["rtl_trace"]["locations"])
    assert any(ref["role"] == "register_assignment" and ref["line"] == 6 and ref["end_line"] == 7
               for ref in cdc["rtl_trace"]["locations"])
    assert any(ref["role"] == "combinational_assignment" and ref["line"] == 9
               for ref in cdc["rtl_trace"]["locations"])
    assert "CDC-002" in cdc["related_checks"]
    assert all("rtl_trace" in item for check in result["checks"] for item in check["findings"])
    # Model independent source reset for the unit test; no fresh EDA run is claimed.
    from dataclasses import replace
    design.inputs["ra"] = "ra"
    design.registers["q"] = replace(design.registers["q"], reset="ra", reset_edge="negedge")
    rdc = run_rdc(design, cfg)
    assert sum(rdc["review_counts"].values()) == rdc["assessment_counts"]["REVIEW"]
    items = [item for check in rdc["checks"] for item in check["findings"]]
    crossing = next(item for item in items if "crossing_id" in item)
    assert crossing["crossing_id"] == "RDC-X001"
    assert crossing["rtl_trace"]["path"] == cdc["rtl_trace"]["path"]
    assert all("rtl_trace" in item for item in items)
    assert "RDC-014" in crossing["related_checks"]
    assert crossing["rtl_trace"]["unlocated_signals"]


def test_trace_does_not_invent_cross_file_end_or_configuration_position():
    """Missing and cross-file AST coordinates cannot become invented spans."""
    from flexsoc.tasks.dv.rtl.crossing.design import SourceLocation
    loc = SourceLocation.from_node({"source_file_start": "a.sv", "source_line_start": 8,
                                    "source_file_end": "b.sv", "source_line_end": 19}, "register_assignment")
    assert loc.file == "a.sv" and loc.line == 8 and loc.end_line is None
    assert SourceLocation.from_node({"source_line": 3}, "process_start") is None
    result = run_checks(Design(), {}, (), {"missing": ("clk",)})
    finding = next(c for c in result["checks"] if c["id"] == "CDC-017")["findings"][0]
    assert finding["rtl_trace"]["kind"] == "UNAVAILABLE"
    assert finding["rtl_trace"]["configuration_reference"].endswith("intent.tcl")
    assert finding["rtl_trace"]["locations"] == []


def test_boundary_input_intent_requires_explicit_launch_clock():
    """A receiving frontier alone cannot certify an externally driven port."""
    port = {"name": "data_i", "direction": "input", "role": "data", "io_clock_complete": True,
            "io_clock_sources": ["a"], "io_data_sink": "observed"}
    config = {"clock_domains": [{"clock": "a"}, {"clock": "b"}]}
    ports = tuple({"name": name, "direction": "input", "role": "clock-candidate"} for name in ("a", "b")) + (port,)
    findings = checks(Design(), config, ports)["CDC-018"]["findings"]
    assert len(findings) == 1 and findings[0]["port"] == "data_i"
    config["input_clock_domains"] = {"data_i": "b"}
    findings = checks(Design(), config, ports)["CDC-018"]["findings"]
    assert len(findings) == 1 and findings[0]["expected_clock"] == "b"
    config["input_clock_domains"] = {"data_i": "a"}
    assert not checks(Design(), config, ports)["CDC-018"]["findings"]


def test_bounded_gray_evaluator_rejects_non_gray_and_external_state():
    """Prove a small pure encoder on all words; reject unsupported dependencies."""
    from flexsoc.tasks.dv.rtl.crossing.structural import _bounded_gray_function

    typ = "logic[3:0]"
    right = {"kind": "BinaryOp", "type": typ, "op": "BinaryXor", "left": named("arg", typ),
             "right": {"kind": "BinaryOp", "op": "LogicalShiftRight", "type": typ,
                       "left": named("arg", typ), "right": dict(integer(1), type=typ)}}
    assign = dict(assignment(named("ret", typ), right), isNonBlocking=False)
    function = {"subroutineKind": "Function", "defaultLifetime": "Automatic", "returnType": typ,
                "arguments": [{"addr": "arg", "direction": "In", "type": typ}],
                "members": [{"kind": "Variable", "addr": "ret", "lifetime": "Automatic",
                             "type": typ, "flags": "compiler_generated"}],
                "body": {"kind": "ExpressionStatement", "expr": assign}}
    assert _bounded_gray_function(function) == 4
    assign["right"] = named("arg", typ)
    assert _bounded_gray_function(function) is None
    assign["right"] = right
    right["left"] = named("external", typ)
    assert _bounded_gray_function(function) is None


def test_qualified_gray_screening_retains_protocol_obligations():
    """Close only the observed protected word; an unqualified split group stays open."""
    typ = "logic[3:0]"
    design = Design(inputs={"a": "clk_a", "b": "clk_b", "r": "rst_n"},
                    types={name: typ for name in ("gray", "meta", "sync", "other")})
    for name, clock, direct in (("gray", "a", ""), ("meta", "b", "gray"), ("sync", "b", "meta")):
        design.registers[name] = Register(name, clock, "r", "posedge", "negedge", "probe.sv", 1,
                                          frozenset({direct}) if direct else frozenset(), False, direct, "negedge", 0)
    # Test the check layer with established extractor facts, not a simulated tool result.
    design.gray_encodings["gray"] = "binary"
    design.gray_sequences.add("gray")
    observed = checks(design)
    assert observed["CDC-008"]["findings"][0]["status"] == "PASS"
    assert observed["CDC-009"]["findings"][0]["status"] == "PASS"
    assert observed["CDC-004"]["findings"][0]["assessment_obligation"]
    assert observed["CDC-015"]["findings"][0]["status"] == "PASS"
    assert observed["CDC-015"]["findings"][0]["obligation"]
    design.registers["other"] = Register("other", "b", "r", "posedge", "negedge", "probe.sv", 2,
                                          frozenset({"gray"}), False, "gray")
    observed = checks(design)
    assert observed["CDC-009"]["findings"][0]["status"] == "REVIEW"
    assert observed["CDC-009"]["findings"][0]["obligation"]
    del design.registers["other"]
    design.gray_sequences.clear()
    observed = checks(design)
    assert observed["CDC-015"]["findings"][0]["status"] == "REVIEW"
    assert observed["CDC-008"]["findings"][0]["status"] == "REVIEW"
    assert observed["CDC-009"]["findings"][0]["status"] == "REVIEW"


def test_owned_ast_normalization_matches_non_mutating_path():
    """An owned parsed AST can be reused without changing type-selection semantics."""
    from copy import deepcopy
    from flexsoc.tasks.dv.rtl.crossing.structural import _normalize_types

    packed = "struct packed{logic[3:0] data;logic valid;} packet_t"
    ast = {"members": [
        {"kind": "MemberAccess", "type": "logic[3:0]", "member": "data",
         "value": named("packet", packed)},
        {"kind": "ElementSelect", "type": "logic[3:0]", "value": named("array", "logic[3:0][1:0]"),
         "selector": integer(1)},
    ]}
    untouched = deepcopy(ast)
    expected = _normalize_types(ast)
    assert ast == untouched
    assert _normalize_types(untouched, consume_ast=True) is untouched
    assert untouched == expected
    assert expected["members"][0]["kind"] == "RangeSelect"
