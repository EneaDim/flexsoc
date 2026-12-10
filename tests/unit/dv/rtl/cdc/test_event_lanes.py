"""Regression cases for selected event roots and observed synchronizer structure."""
from test_packed_paths import (assignment, checks, design_from, named, port, process,
                               select, variable, wire)
from flexsoc.tasks.dv.rtl.crossing.design import DataWrite, Design, Register


def test_selected_reset_root_through_hierarchy():
    """Resolve one selected reset bit without confusing the other lane."""
    typ = "logic[1:0]"
    design = design_from(port("clk"), port("d"), variable("reset_vec", typ),
                         variable("rst"), variable("rst_alias"),
                         process("clk", assignment(named("reset_vec", typ), named("d"))),
                         wire(named("rst"), select("reset_vec", 0)),
                         wire(named("rst_alias"), named("rst")))
    assert design.domain("rst_alias", "posedge") == ("top.reset_vec[0]", "posedge")
    assert design.origin("rst_alias") == ""


def test_direct_stages_with_unresolved_reset_are_not_reported_missing():
    """Recognize physical stage connectivity without claiming reset protection."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b"})
    design.registers["q"] = Register("q", "a", "", "posedge", "", "top.sv", 1, frozenset(), True)
    design.registers["m"] = Register("m", "b", "internal", "posedge", "posedge", "top.sv", 2, frozenset({"q"}), True, "q")
    design.registers["s"] = Register("s", "b", "internal", "posedge", "posedge", "top.sv", 3, frozenset({"m"}), True, "m")
    observed = checks(design)
    assert not observed["CDC-005"]["findings"]
    assert not observed["CDC-007"]["findings"]
    assert observed["CDC-004"]["findings"][0]["protection"] == "RESET_UNRESOLVED"


def test_ambiguous_event_wire_is_not_resolved():
    """Never infer a clock or reset from multiple observed drivers."""
    typ = "logic[1:0]"
    design = design_from(port("clk"), port("a"), port("b"), variable("vec", typ), variable("rst"),
                         process("clk", assignment(named("vec", typ), named("a"))),
                         wire(named("rst"), select("vec", 0)), wire(named("rst"), named("b")))
    assert design.domain("rst", "posedge") == ("", "")


def test_guarded_gray_function_and_direct_vector_chain():
    """Recognize a width-preserving function with a local increment, not its name."""
    from test_packed_paths import integer
    typ = "logic[3:0]"
    arg = {"kind": "FormalArgument", "addr": "arg", "name": "arg", "type": typ, "direction": "In"}
    local = {**variable("next", typ), "lifetime": "Automatic"}
    expression = {"kind": "BinaryOp", "type": typ, "op": "BinaryXor", "left": named("next", typ),
                  "right": {"kind": "BinaryOp", "type": typ, "op": "LogicalShiftRight",
                            "left": named("next", typ), "right": integer(1)}}
    update = assignment(named("next", typ), {"kind": "BinaryOp", "type": typ, "op": "Add",
                                            "left": named("arg", typ), "right": integer(1)})
    function = {"kind": "Subroutine", "addr": "fn", "name": "not_a_magic_name",
                "subroutineKind": "Function", "defaultLifetime": "Automatic", "returnType": typ,
                "arguments": [arg], "members": [arg, local], "body": {"kind": "List", "list": [
                    {"kind": "VariableDeclaration", "symbol": "next"},
                    {"kind": "ExpressionStatement", "expr": update}, {"kind": "Return", "expr": expression}]}}
    call = {"kind": "Call", "subroutine": "fn not_a_magic_name", "type": typ, "arguments": [named("bin", typ)]}
    guarded = {"kind": "Conditional", "conditions": [{"expr": named("enable")}],
               "ifTrue": assignment(named("gray", typ), call)}
    members = [port("a"), port("b"), port("enable"), *(variable(x, typ) for x in ("bin", "gray", "meta", "sync")),
               function, process("a", assignment(named("bin", typ), integer(0))), process("a", guarded),
               process("b", assignment(named("meta", typ), named("gray", typ))),
               process("b", assignment(named("sync", typ), named("meta", typ)))]
    observed = checks(design_from(*members))
    assert observed["CDC-015"]["findings"]
    assert observed["CDC-004"]["findings"][0]["protection"] == "DIRECT_CHAIN"
    assert not observed["CDC-010"]["findings"]
    # A function with the same name but a different expression is not accepted.
    expression["right"]["right"] = integer(2)
    observed = checks(design_from(*members))
    assert not observed["CDC-015"]["findings"]
    assert observed["CDC-010"]["findings"]


def test_scalar_mailbox_is_not_mistaken_for_a_missing_synchronizer():
    """A scalar payload can have the same handshake obligation as a vector."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b"})
    for name, clock, reads, direct in (
        ("req", "a", (), ""), ("req1", "b", ("req",), "req"), ("req2", "b", ("req1",), "req1"),
        ("ack", "b", (), ""), ("ack1", "a", ("ack",), "ack"), ("ack2", "a", ("ack1",), "ack1"),
        ("data", "a", ("ack2",), ""), ("dst", "b", ("data", "req2"), ""),
    ):
        design.registers[name] = Register(name, clock, "", "posedge", "", "top.sv", 1, frozenset(reads), True, direct)
    design.register_controls["dst"] = {("req2", None)}
    design.register_controls["data"] = {("ack2", None)}
    design.register_writes["dst"] = [DataWrite(frozenset({("data", None)}), (), frozenset({("req2", None)}))]
    design.register_writes["data"] = [DataWrite(frozenset({("input_data", None)}), (), frozenset({("ack2", None)}))]
    observed = checks(design)
    assert observed["CDC-014"]["findings"]
    item = next(f for f in observed["CDC-004"]["findings"] if f["source"]["name"] == "data")
    assert item["protection"] == "BUNDLED_DATA_CANDIDATE"


def test_known_different_resets_are_not_called_compatible():
    """Keep the observed direct topology distinct from reset compatibility."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b", "ra": "rst_a", "rb": "rst_b"})
    design.registers["q"] = Register("q", "a", "", "posedge", "", "top.sv", 1, frozenset(), True)
    design.registers["m"] = Register("m", "b", "ra", "posedge", "posedge", "top.sv", 2, frozenset({"q"}), True, "q")
    design.registers["s"] = Register("s", "b", "rb", "posedge", "posedge", "top.sv", 3, frozenset({"m"}), True, "m")
    observed = checks(design)
    assert observed["CDC-004"]["findings"][0]["protection"] == "RESET_MISMATCH"
    assert not observed["CDC-005"]["findings"]


def test_reconvergence_preserves_launches_and_groups_receivers():
    """Group the same convergence without claiming unrelated sources are correlated."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b"})
    for name, clock, reads, direct in (
        ("x", "a", (), ""), ("y", "a", (), ""),
        ("x1", "b", ("x",), "x"), ("x2", "b", ("x1",), "x1"),
        ("y1", "b", ("y",), "y"), ("y2", "b", ("y1",), "y1"),
        ("out1", "b", ("x2", "y2"), ""), ("out2", "b", ("x2", "y2"), ""),
    ):
        design.registers[name] = Register(name, clock, "", "posedge", "", "top.sv", 1, frozenset(reads), True, direct)
    observed = checks(design)["CDC-011"]["findings"]
    assert len(observed) == 1
    assert observed[0]["receivers"] == ["out1", "out2"]
    assert observed[0]["shared_launches"] == []
    assert "correlation is unproven" in observed[0]["message"]
    design.registers["y1"] = Register("y1", "b", "", "posedge", "", "top.sv", 1, frozenset({"x"}), True, "x")
    observed = checks(design)["CDC-011"]["findings"]
    assert observed[0]["shared_launches"] == ["x"]


def test_explicit_async_violation_and_unknown_intent():
    """A definite one-stage scalar crossing fails; unknown intent remains review."""
    design = design_from(port("a"), port("b"), port("d"), variable("q"), variable("meta"),
                         process("a", assignment(named("q"), named("d"))),
                         process("b", assignment(named("meta"), named("q"))))
    config = {"clock_relationships": [{"clocks": ["a", "b"], "relation": "asynchronous"}]}
    assert checks(design, config)["CDC-005"]["status"] == "FAIL"
    assert checks(design)["CDC-005"]["status"] == "REVIEW"
    design.limitations.add("Opaque dependency")
    assert checks(design, config)["CDC-005"]["status"] == "REVIEW"


def test_toggle_pulse_candidate_requires_real_delayed_xor():
    """Observe a pulse decoder only for a synchronized toggle and delayed copy."""
    toggle = {"kind": "UnaryOp", "type": "logic", "op": "BitwiseNot", "operand": named("q")}
    decoder = {"kind": "BinaryOp", "type": "logic", "op": "BinaryXor", "left": named("sync"), "right": named("delay")}
    members = [port("a"), port("b"), port("pulse", "Out"), *(variable(n) for n in ("q", "meta", "sync", "delay")),
               process("a", assignment(named("q"), toggle)), process("b", assignment(named("meta"), named("q"))),
               process("b", assignment(named("sync"), named("meta"))), process("b", assignment(named("delay"), named("sync"))),
               wire(named("pulse"), decoder)]
    found = checks(design_from(*members))["CDC-014"]["findings"]
    assert found[0]["protocol"] == "TOGGLE_PULSE" and found[0]["status"] == "REVIEW"
    decoder["op"] = "BinaryAnd"
    assert not checks(design_from(*members))["CDC-014"]["findings"]


def test_selected_clock_expression_direct_event():
    """Normalize an exact selected event without relying on an intermediate alias."""
    member = process("unused", assignment(named("q"), named("d")))
    member["body"]["timing"]["expr"] = select("clocks", 0)
    design = design_from(port("clocks", type_name="logic[1:0]"), port("d"), variable("q"), member)
    reg = design.registers["q"]
    assert reg.events_complete
    assert design.domain(reg.clock, reg.edge) == ("clocks[0]", "posedge")


def test_handshake_guard_must_cover_actual_data_writes():
    """A guard on another write must not qualify an unconditional payload capture."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b"}, types={"data": "logic[7:0]"})
    for name, clock, reads, scalar, direct in (
        ("req", "a", (), True, ""), ("req1", "b", ("req",), True, "req"), ("req2", "b", ("req1",), True, "req1"),
        ("ack", "b", (), True, ""), ("ack1", "a", ("ack",), True, "ack"), ("ack2", "a", ("ack1",), True, "ack1"),
        ("data", "a", ("ack2",), False, ""), ("dst", "b", ("data", "req2"), False, ""),
    ):
        design.registers[name] = Register(name, clock, "", "posedge", "", "top.sv", 1, frozenset(reads), scalar, direct)
    design.register_controls["dst"] = {("req2", None)}
    design.register_controls["data"] = {("ack2", None)}
    design.register_writes["data"] = [DataWrite(frozenset({("d", None)}), (), frozenset({("ack2", None)}))]
    guarded = DataWrite(frozenset({("data", None)}), (), frozenset({("req2", None)}))
    unguarded = DataWrite(frozenset({("data", None)}), ())
    unrelated = DataWrite(frozenset({("other", None)}), (), frozenset({("req2", None)}))
    for writes, expected in (([guarded], True), ([guarded, unguarded], False), ([unrelated, unguarded], False)):
        design.register_writes["dst"] = writes
        observed = checks(design)
        assert bool(observed["CDC-014"]["findings"]) is expected
        control = next(f for f in observed["CDC-010"]["findings"] if f["source"]["name"] == "data")
        assert bool(control["control_candidates"]) is expected


def test_reconvergence_distinguishes_independent_receiving_lanes():
    """Report convergence on one receiving lane, not separate direct packed lanes."""
    from test_packed_paths import concat
    members = [port("a"), port("b"), port("d"), *(variable(n) for n in ("x", "y", "x1", "x2", "y1", "y2")),
               variable("out", "logic[1:0]"), variable("joined"),
               process("a", assignment(named("x"), named("d"))),
               process("a", assignment(named("y"), named("d"))),
               process("b", assignment(named("x1"), named("x"))),
               process("b", assignment(named("x2"), named("x1"))),
               process("b", assignment(named("y1"), named("y"))),
               process("b", assignment(named("y2"), named("y1"))),
               process("b", assignment(named("out", "logic[1:0]"), concat(named("x2"), named("y2"))))]
    assert not checks(design_from(*members))["CDC-011"]["findings"]
    expr = {"kind": "BinaryOp", "type": "logic", "op": "BinaryXor", "left": named("x2"), "right": named("y2")}
    items = checks(design_from(*members, process("b", assignment(named("joined"), expr))))["CDC-011"]["findings"]
    assert len(items) == 1 and items[0]["receivers"] == ["top.joined"]


def test_latch_dataflow_does_not_hide_inter_clock_dependency():
    """Keep the launch through an enabled latch while marking timing incomplete."""
    latch = {"kind": "ProceduralBlock", "procedureKind": "AlwaysLatch", "body": {
        "kind": "Conditional", "conditions": [{"expr": named("en")}],
        "ifTrue": assignment(named("mid"), named("src"))}}
    design = design_from(port("a"), port("b"), port("en"), port("d"),
                         variable("src"), variable("mid"), variable("dst"),
                         process("a", assignment(named("src"), named("d"))), latch,
                         process("b", assignment(named("dst"), named("mid"))))
    assert design.launch_bits("dst").keys() == {"src"}
    assert any("Latch dataflow" in item for item in design.limitations)
    observed = checks(design)
    assert observed["CDC-004"]["findings"][0]["source"]["name"] == "top.src"
    assert observed["CDC-012"]["findings"]


def test_event_logic_inventory_groups_receivers_and_distinguishes_mux():
    """Describe clock mux inputs and receiving inventory without asserting safe switching."""
    mux = {"kind": "ConditionalOp", "type": "logic", "conditions": [{"expr": named("select")}],
           "left": named("a"), "right": named("b")}
    design = design_from(port("a"), port("b"), port("select"), port("d"), variable("gated"),
                         variable("x"), variable("y"), wire(named("gated"), mux),
                         process("gated", assignment(named("x"), named("d"))),
                         process("gated", assignment(named("y"), named("d"))))
    observed = checks(design, {"clock_domains": [{"clock": "a"}, {"clock": "b"}]})["CDC-013"]["findings"]
    assert len(observed) == 1
    assert observed[0]["logic_shapes"] == ["MUX"]
    assert observed[0]["declared_event_inputs"] == ["a", "b"]
    assert observed[0]["other_boundary_inputs"] == ["select"]
    assert observed[0]["receivers"] == ["top.x", "top.y"]
    assert observed[0]["status"] == "REVIEW"


def test_third_synchronizer_stage_can_drive_capture_control():
    """Use a later direct stage as a candidate, but not a stage with logic or a different reset."""
    from flexsoc.tasks.dv.rtl.cdc.checks import check_synchronizer_candidates, find_crossings
    design = Design(inputs={"a": "clk_a", "b": "clk_b", "r": "rst"})
    for name, clock, reads, direct in (("q", "a", (), ""), ("meta", "b", ("q",), "q"),
                                        ("sync", "b", ("meta",), "meta"), ("third", "b", ("sync",), "sync")):
        design.registers[name] = Register(name, clock, "", "posedge", "", "top.sv", 1, frozenset(reads), True, direct)
    _, controls, _ = check_synchronizer_candidates(design, find_crossings(design, {}))
    assert controls["third"] == {"q"}
    design.registers["third"] = Register("third", "b", "r", "posedge", "posedge", "top.sv", 1,
                                         frozenset({"sync"}), True, "sync")
    _, controls, _ = check_synchronizer_candidates(design, find_crossings(design, {}))
    assert "third" not in controls


def test_common_launch_reassembled_into_distinct_lanes_is_still_reported():
    """Do not suppress word-level correlation when the same launch follows two chains."""
    from test_packed_paths import concat
    members = [port("a"), port("b"), port("d"), *(variable(n) for n in ("x", "x1", "x2", "y1", "y2")),
               variable("out", "logic[1:0]"), process("a", assignment(named("x"), named("d"))),
               process("b", assignment(named("x1"), named("x"))), process("b", assignment(named("x2"), named("x1"))),
               process("b", assignment(named("y1"), named("x"))), process("b", assignment(named("y2"), named("y1"))),
               process("b", assignment(named("out", "logic[1:0]"), concat(named("x2"), named("y2"))))]
    items = checks(design_from(*members))["CDC-011"]["findings"]
    assert len(items) == 1 and items[0]["shared_launches"] == ["top.x"]
    assert items[0]["receiver_locations"][0]["receiving_lanes"] == [0, 1]


def test_disjoint_static_event_wire_drivers_are_not_ambiguous():
    """Resolve a clock lane written separately from another packed lane."""
    typ = "logic[1:0]"
    design = design_from(port("a"), port("b"), port("d"), variable("bus", typ), variable("clk"),
                         variable("q"), wire(select("bus", 0), named("a")),
                         wire(select("bus", 1), named("b")), wire(named("clk"), select("bus", 0)),
                         process("clk", assignment(named("q"), named("d"))))
    assert design.domain("clk", "posedge") == ("a", "posedge")
    assert "bus" not in design.ambiguous_event_wires
    # An overlapping driver must still prevent a proven event identity.
    conflict = design_from(port("a"), port("b"), variable("bus", typ), variable("clk"),
                           wire(select("bus", 0), named("a")), wire(select("bus", 0), named("b")),
                           wire(named("clk"), select("bus", 0)))
    assert conflict.domain("clk", "posedge") == ("", "")


def test_declared_synchronous_reset_preserves_direct_synchronizer_topology():
    """Recognize an unconditional release chain only with explicit reset intent."""
    from flexsoc.tasks.dv.rtl.crossing.structural import load_design
    from test_packed_paths import integer
    def stage(target, source):
        """Create a synchronous reset branch and direct data update."""
        return process("b", {"kind": "Conditional", "conditions": [{"expr": named("r")}],
                             "ifTrue": assignment(named(target), integer(0)),
                             "ifFalse": assignment(named(target), named(source))})
    members = [port("a"), port("b"), port("r"), port("d"), *(variable(n) for n in ("q", "meta", "sync")),
               process("a", assignment(named("q"), named("d"))), stage("meta", "q"), stage("sync", "meta")]
    ast = {"design": {"members": [{"kind": "Instance", "name": "top", "body": {"members": members}}]}}
    cfg = {"clock_domains": [{"clock": "a"}, {"clock": "b", "reset": "r", "reset_polarity": "active_high"}]}
    design = load_design(ast, "top", cfg)
    observed = checks(design, cfg)
    assert observed["CDC-004"]["findings"][0]["protection"] == "DIRECT_CHAIN"
    assert not observed["CDC-005"]["findings"]
    design = load_design(ast, "top", {})
    assert checks(design)["CDC-004"]["findings"][0]["protection"] == "NOT_ESTABLISHED"


def test_multiple_writers_cannot_qualify_direct_stage():
    """An ambiguous stage target cannot become a recognized synchronization chain."""
    members = [port("a"), port("b"), port("d"), *(variable(n) for n in ("q", "meta", "sync")),
               process("a", assignment(named("q"), named("d"))),
               process("b", assignment(named("meta"), named("q"))),
               process("b", assignment(named("sync"), named("meta")))]
    assert checks(design_from(*members))["CDC-004"]["findings"][0]["protection"] == "DIRECT_CHAIN"
    for writer in (process("b", assignment(named("sync"), named("d"))), wire(named("sync"), named("d"))):
        design = design_from(*members, writer)
        item = next(f for f in checks(design)["CDC-004"]["findings"] if f["destination"]["name"] == "top.meta")
        assert item["protection"] == "NOT_ESTABLISHED"


def test_elaborated_parameter_reset_and_single_combinational_alias():
    """Use parameter identity/value, and reject guarded or computed procedural aliases."""
    from flexsoc.tasks.dv.rtl.cdc.checks import run_checks
    from test_packed_paths import integer
    parameter = {"kind": "Parameter", "addr": "param", "name": "ResetValue", "type": "logic",
                 "value": "1'b0", "initializer": integer(1)}

    def stage(target, source):
        """Build a parameterized asynchronous reset stage."""
        stmt = {"kind": "Conditional", "conditions": [{"expr": named("rst")}],
                "ifTrue": assignment(named(target), named("param")),
                "ifFalse": assignment(named(target), named(source))}
        member = process("b", stmt)
        member["body"]["timing"] = {"kind": "EventList", "events": [member["body"]["timing"],
                                      {"kind": "SignalEvent", "edge": "PosEdge", "expr": named("rst")}]}
        return member

    comb = {"kind": "ProceduralBlock", "procedureKind": "AlwaysComb", "body": {
        "kind": "ExpressionStatement", "expr": assignment(named("alias"), named("q"))}}
    members = [port("a"), port("b"), port("rst"), port("d"), parameter,
               *(variable(n) for n in ("q", "alias", "meta", "sync")),
               process("a", assignment(named("q"), named("d"))), comb, stage("meta", "alias"), stage("sync", "meta")]
    result = run_checks(design_from(*members), {})
    assert result["assessment_counts"] == {"PASS": 1, "FAIL": 0, "REVIEW": 0}
    parameter["value"] = "1'bx"
    result = run_checks(design_from(*members), {})
    assert result["assessment_counts"]["PASS"] == 0
    parameter["value"] = "1'b0"
    comb["body"] = {"kind": "Conditional", "conditions": [{"expr": named("d")}],
                    "ifTrue": assignment(named("alias"), named("q"))}
    assert run_checks(design_from(*members), {})["assessment_counts"]["PASS"] == 0


def test_assessment_is_local_and_never_waives_missing_intent_or_coverage():
    """Report a direct structural chain independently of the overall review status."""
    from flexsoc.tasks.dv.rtl.cdc.checks import run_checks
    members = [port("a"), port("b"), port("d"), *(variable(n) for n in ("q", "meta", "sync")),
               process("a", assignment(named("q"), named("d"))),
               process("b", assignment(named("meta"), named("q")))]
    cfg = {"clock_relationships": [{"clocks": ["a", "b"], "relation": "asynchronous"}]}
    result = run_checks(design_from(*members), cfg)
    assert result["assessment_counts"] == {"PASS": 0, "FAIL": 1, "REVIEW": 0}
    assert run_checks(design_from(*members), {})["assessment_counts"]["REVIEW"] == 1
    members.append(process("b", assignment(named("sync"), named("meta"))))
    design = design_from(*members)
    design.limitations.add("Unrelated unsupported expression")
    result = run_checks(design, {})
    assert result["technical_status"] == "REVIEW"
    assert result["assessment_counts"] == {"PASS": 1, "FAIL": 0, "REVIEW": 0}


def test_known_internal_reset_final_override_is_not_arbitrary_enable():
    """Classify a final nonblocking reset override only with independent reset evidence."""
    from flexsoc.tasks.dv.rtl.rdc.checks import run_checks as run_rdc
    from test_packed_paths import integer

    def write(target, value):
        """Build a nonblocking sequential assignment."""
        return {**assignment(named(target), value), "isNonBlocking": True}

    def async_process(target, reset, data):
        """Build an observed asynchronous reset event."""
        member = process("b", {"kind": "Conditional", "conditions": [{"expr": named(reset)}],
                               "ifTrue": write(target, integer(0)), "ifFalse": write(target, data)})
        member["body"]["timing"] = {"kind": "EventList", "events": [member["body"]["timing"],
                                      {"kind": "SignalEvent", "edge": "PosEdge", "expr": named(reset)}]}
        return member

    members = [port("b"), port("rst"), port("d"), port("en"),
               *(variable(n) for n in ("local", "src", "dst")),
               async_process("local", "rst", named("d")), async_process("src", "local", named("d"))]
    for guard, expected in (("local", "synchronous"), ("en", "no_observed_reset")):
        sink = process("b", {"kind": "List", "list": [write("dst", named("src")),
                       {"kind": "Conditional", "conditions": [{"expr": named(guard)}],
                        "ifTrue": write("dst", integer(0))}]})
        result = run_rdc(design_from(*members, sink), {})
        rule = "RDC-009" if expected == "synchronous" else "RDC-010"
        item = next(f for c in result["checks"] if c["id"] == rule for f in c["findings"]
                    if f["destination"]["name"] == "top.dst")
        assert item["destination_reset_type"] == expected and item["assessment"] == "REVIEW"
        assert sum(result["assessment_counts"].values()) == result["crossing_count"]
