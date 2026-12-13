"""Check asynchronous reset dependencies and independent RDC status."""
from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
from flexsoc.tasks.dv.rtl.rdc.checks import run_checks


def test_resetless_and_polarity():
    """Report a resetless receiving signal and contradictory reset polarity."""
    design = Design(inputs={"c": "clk", "r": "rst_n"})
    design.registers["a"] = Register("a", "c", "r", "posedge", "negedge", "a.sv", 2, frozenset())
    design.registers["b"] = Register("b", "c", "", "posedge", "", "b.sv", 3, frozenset({"a"}))
    config = {"clock_domains": [{"clock": "clk", "reset": "rst_n", "reset_polarity": "active_high"}]}
    result = run_checks(design, config)
    checks = {c["id"]: c for c in result["checks"]}
    assert checks["RDC-002"]["status"] == "FAIL"
    assert checks["RDC-010"]["findings"][0]["destination"]["name"] == "b"
    assert checks["RDC-015"]["status"] == "REVIEW"
    assert checks["RDC-015"]["findings"][0]["obligation"]
    assert not checks["RDC-015"]["findings"][0]["direct_reset_guard"]
    assert checks["RDC-014"]["coverage"] == "OBLIGATION_ONLY"
    config["clock_domains"][0]["reset_polarity"] = "active_low"
    assert run_checks(design, config)["technical_status"] == "REVIEW"


def test_reset_sync_candidate_and_tap():
    """Recognize a simple two-stage constant-release chain and detect a tap."""
    design = Design(inputs={"c": "clk", "r": "rst_n"})
    design.registers["first"] = Register("first", "c", "r", "posedge", "negedge", "a.sv", 1,
                                         frozenset(), True, "", "negedge", 0, 1)
    design.registers["second"] = Register("second", "c", "r", "posedge", "negedge", "a.sv", 2,
                                          frozenset({"first"}), True, "first", "negedge", 0)
    design.registers["sink"] = Register("sink", "c", "second", "posedge", "negedge", "a.sv", 3, frozenset())
    result = run_checks(design, {})
    candidate = next(c for c in result["checks"] if c["id"] == "RDC-007")["findings"]
    assert candidate[0]["chain"] == ["first", "second"]
    assert candidate[0]["status"] == "PASS" and candidate[0]["obligation"]
    propagation = next(c for c in result["checks"] if c["id"] == "RDC-013")["findings"]
    assert any(item["status"] == "PASS" and item["receivers"] == ["sink"] for item in propagation)
    design.outputs.add("first")
    result = run_checks(design, {})
    assert next(c for c in result["checks"] if c["id"] == "RDC-008")["findings"]
    assert not next(c for c in result["checks"] if c["id"] == "RDC-007")["findings"]
    propagation = next(c for c in result["checks"] if c["id"] == "RDC-013")["findings"]
    assert any(item["status"] == "REVIEW" and item["receivers"] == ["sink"] for item in propagation)


def test_reset_inversion_polarity():
    """Compare polarity relative to the original reset input, not a local name."""
    design = Design(inputs={"c": "clk", "r": "rst_n"})
    design.links["inv"].add("r")
    design.aliases["inv"].add("r")
    design.inverted.add(("inv", "r"))
    config = {"clock_domains": [{"clock": "clk", "reset": "rst_n", "reset_polarity": "active_low"}]}
    design.registers["a"] = Register("a", "c", "inv", "posedge", "posedge", "a.sv", 2, frozenset())
    assert not next(c for c in run_checks(design, config)["checks"] if c["id"] == "RDC-002")["findings"]
    design.registers["a"] = Register("a", "c", "inv", "posedge", "negedge", "a.sv", 2, frozenset())
    assert next(c for c in run_checks(design, config)["checks"] if c["id"] == "RDC-002")["status"] == "FAIL"


def test_unresolved_event_is_not_a_resetless_destination():
    """Do not turn an ambiguous sequential event into a known resetless register."""
    design = Design(inputs={"c": "clk", "r": "rst_n"})
    design.registers["a"] = Register("a", "c", "r", "posedge", "negedge", "a.sv", 1, frozenset())
    design.registers["b"] = Register("b", "", "", "", "", "a.sv", 2, frozenset({"a"}), events_complete=False)
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert observed["RDC-001"]["findings"]
    assert observed["RDC-009"]["findings"][0]["destination_resetless"] is False
    assert not observed["RDC-010"]["findings"]


def test_reset_propagation_reports_multiple_boundary_roots():
    """Expose the origins of a combinational reset instead of choosing one family."""
    design = Design(inputs={"c": "clk", "r1": "rst_a_n", "r2": "rst_b_n"})
    design.links["gated"].update({"r1", "r2"})
    design.combinational.add("gated")
    design.registers["sink"] = Register("sink", "c", "gated", "posedge", "negedge", "a.sv", 3, frozenset())
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert observed["RDC-012"]["findings"]
    assert observed["RDC-013"]["findings"][0]["boundary_inputs"] == ["rst_a_n", "rst_b_n"]


def test_reset_guard_polarity_for_actual_source_data_writes():
    """Distinguish correct, inverted and incompletely guarded source data updates."""
    from flexsoc.tasks.dv.rtl.crossing.structural import load_design

    def named(symbol):
        """Create an authored scalar signal expression."""
        return {"kind": "NamedValue", "type": "logic", "symbol": symbol}

    def guard(expr, yes, no=None):
        """Construct a procedural conditional with explicit branch truth."""
        return {"kind": "Conditional", "conditions": [{"expr": expr}], "ifTrue": yes, "ifFalse": no}

    def assign(left, right):
        """Construct one authored sequential write."""
        return {"kind": "Assignment", "left": named(left), "right": right}

    def process(clock, stmt, reset=None):
        """Construct a clocked process with optional asynchronous reset event."""
        events = [{"kind": "SignalEvent", "edge": "PosEdge", "expr": named(clock)}]
        if reset:
            events.append({"kind": "SignalEvent", "edge": "NegEdge", "expr": named(reset)})
        timing = {"kind": "EventList", "events": events} if reset else events[0]
        return {"kind": "ProceduralBlock", "procedureKind": "AlwaysFF", "body": {
            "kind": "Timed", "timing": timing, "stmt": stmt}}

    not_reset = {"kind": "UnaryOp", "op": "LogicalNot", "type": "logic", "operand": named("rst")}
    zero = {"kind": "IntegerLiteral", "type": "logic", "value": "1'b0"}
    source = process("clk", guard(not_reset, assign("q", zero), assign("q", named("d"))), "rst")
    for body, blocked, expected_levels in (
        (guard(named("rst"), assign("sink", named("q"))), True, [[1]]),
        (guard(not_reset, assign("sink", named("q"))), False, [[0]]),
        ([guard(named("rst"), assign("sink", named("q"))), assign("sink", named("q"))], False, [[1], []]),
    ):
        members = [{"kind": "Port", "name": s, "internalSymbol": s, "type": "logic", "direction": "In"}
                   for s in ("clk", "rst", "d")]
        members += [{"kind": "Variable", "name": s, "addr": s, "type": "logic"} for s in ("q", "sink")]
        members += [source, process("clk", body)]
        ast = {"design": {"members": [{"kind": "Instance", "name": "top", "body": {"members": members}}]}}
        design = load_design(ast, "top")
        observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
        polarity = observed["RDC-017"]["findings"][0]
        assert polarity["asserted_level"] == 0 and polarity["write_guard_levels"] == expected_levels
        assert ("Every observed" in polarity["message"]) is blocked
        assert polarity["status"] == ("PASS" if blocked else "REVIEW")
        assert bool(polarity["obligation"]) is not blocked
        assert observed["RDC-015"]["findings"][0]["obligation"]
        assert observed["RDC-014"]["coverage"] == "OBLIGATION_ONLY"
        assert observed["RDC-014"]["findings"][0]["crossing_count"] == 1


def test_control_domain_and_reset_boundary_intent():
    """Report control-domain mismatch and differing declared reset association."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b", "ra": "rst_a_n", "rb": "rst_b_n"})
    design.registers["source"] = Register("source", "a", "ra", "posedge", "negedge", "top.sv", 1, frozenset())
    design.registers["control"] = Register("control", "a", "ra", "posedge", "negedge", "top.sv", 2, frozenset())
    design.registers["dst"] = Register("dst", "b", "rb", "posedge", "negedge", "top.sv", 3, frozenset({"source", "control"}))
    design.register_controls["dst"] = {("control", None)}
    config = {"clock_domains": [{"clock": "clk_a", "reset": "rst_a_n", "reset_polarity": "active_low"},
                                {"clock": "clk_b", "reset": "rst_a_n", "reset_polarity": "active_low"}]}
    ports = tuple({"name": name, "direction": "input", "role": "clock-candidate" if name.startswith("clk") else "reset-candidate"}
                  for name in design.inputs.values())
    observed = {c["id"]: c for c in run_checks(design, config, ports)["checks"]}
    assert observed["RDC-016"]["findings"][0]["control_clock"] == ["clk_a", "posedge"]
    assert any(item.get("observed_reset") == "rst_b_n" for item in observed["RDC-018"]["findings"])


def test_packed_reset_release_and_intermediate_tap():
    """Recognize a four-bit reset shift and distinguish a functional intermediate tap."""
    from flexsoc.tasks.dv.rtl.crossing.structural import load_design

    def named(symbol, typ="logic"):
        """Build an authored signal reference."""
        return {"kind": "NamedValue", "symbol": symbol, "type": typ}

    def literal(value, typ="logic"):
        """Build a known literal expression."""
        return {"kind": "IntegerLiteral", "type": typ, "value": value, "constant": value}

    def assign(left, right):
        """Build an authored assignment."""
        return {"kind": "Assignment", "left": left, "right": right, "isNonBlocking": True}

    def proc(reset, yes, no):
        """Create a process with a simple positive asynchronous reset."""
        return {"kind": "ProceduralBlock", "procedureKind": "AlwaysFF", "body": {
            "kind": "Timed", "timing": {"kind": "EventList", "events": [
                {"kind": "SignalEvent", "edge": "PosEdge", "expr": named("clk")},
                {"kind": "SignalEvent", "edge": "PosEdge", "expr": named(reset)}]},
            "stmt": {"kind": "Conditional", "conditions": [{"expr": named(reset)}],
                     "ifTrue": yes, "ifFalse": no}}}

    def select(index):
        """Select one lane of the reset register."""
        return {"kind": "ElementSelect", "type": "logic", "value": named("vec", "logic[3:0]"),
                "selector": literal(str(index), "int")}

    typ = "logic[3:0]"
    tail = {"kind": "RangeSelect", "type": "logic[2:0]", "value": named("vec", typ),
            "left": literal("3", "int"), "right": literal("1", "int"), "selectionKind": "Simple"}
    shift = {"kind": "Concatenation", "type": typ, "operands": [literal("1'b0"), tail]}
    members = [{"kind": "Port", "name": name, "internalSymbol": name, "type": "logic", "direction": "In"}
               for name in ("clk", "rst", "d")]
    members += [{"kind": "Variable", "name": name, "addr": name, "type": t}
                for name, t in (("vec", typ), ("local", "logic"), ("sink", "logic"), ("tap", "logic"))]
    members += [proc("rst", assign(named("vec", typ), literal("4'b1111", typ)), assign(named("vec", typ), shift)),
                {"kind": "ContinuousAssign", "assignment": assign(named("local"), select(0))},
                proc("local", assign(named("sink"), literal("1'b0")), assign(named("sink"), named("d")))]
    ast = {"design": {"members": [{"kind": "Instance", "name": "top", "body": {"members": members}}]}}
    design = load_design(ast, "top")
    assert design.reset_shifts["vec"] == (1, (3, 2, 1, 0))
    assert design.domain("local", "posedge") == ("top.vec[0]", "posedge")
    config = {"clock_domains": [{"clock": "clk", "reset": "rst"}]}
    observed = {c["id"]: c for c in run_checks(design, config)["checks"]}
    assert not observed["RDC-001"]["findings"] and not observed["RDC-003"]["findings"]
    candidate = observed["RDC-007"]["findings"][0]
    assert candidate["lanes"] == [3, 2, 1, 0] and candidate["status"] == "PASS"
    assert candidate["obligation"]
    assert not observed["RDC-008"]["findings"]
    members.append({"kind": "Port", "name": "tap", "internalSymbol": "tap", "direction": "Out", "type": "logic"})
    members.append({"kind": "ContinuousAssign", "assignment": assign(named("tap"), select(1))})
    observed = {c["id"]: c for c in run_checks(load_design(ast, "top"), config)["checks"]}
    assert observed["RDC-008"]["findings"][0]["consumers"] == ["top.tap"]
    assert not observed["RDC-007"]["findings"]


def test_direct_release_obligation_is_grouped_by_reset_and_clock():
    """Preserve every receiver while avoiding a warning per identical domain."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b", "r": "rst_n"})
    for name, clock in (("q", "a"), ("s", "a"), ("t", "b")):
        design.registers[name] = Register(name, clock, "r", "posedge", "negedge", "top.sv", 1, frozenset())
    observed = next(c for c in run_checks(design, {})["checks"] if c["id"] == "RDC-005")
    assert observed["finding_count"] == 2
    assert [f["receivers"] for f in observed["findings"]] == [["q", "s"], ["t"]]


def test_synchronous_reset_is_not_resetless_or_async_source():
    """Use declared reset intent and a constant first branch to classify reset type."""
    from flexsoc.tasks.dv.rtl.crossing.structural import load_design

    def named(name):
        """Create a scalar reference."""
        return {"kind": "NamedValue", "symbol": name, "type": "logic"}

    def process(name, data, asynchronous=False):
        """Construct an authored reset process with one data and one reset write."""
        events = [{"kind": "SignalEvent", "edge": "PosEdge", "expr": named("clk")}]
        if asynchronous:
            events.append({"kind": "SignalEvent", "edge": "PosEdge", "expr": named("rst")})
        stmt = {"kind": "Conditional", "conditions": [{"expr": named("rst")}],
                "ifTrue": {"kind": "Assignment", "left": named(name), "right": {"kind": "IntegerLiteral", "type": "logic", "value": "1'b0"}},
                "ifFalse": {"kind": "Assignment", "left": named(name), "right": named(data)}}
        return {"kind": "ProceduralBlock", "procedureKind": "AlwaysFF", "body": {"kind": "Timed",
                "timing": {"kind": "EventList", "events": events} if asynchronous else events[0], "stmt": stmt}}

    members = [{"kind": "Port", "name": name, "internalSymbol": name, "type": "logic", "direction": "In"}
               for name in ("clk", "rst", "d")]
    members += [{"kind": "Variable", "name": name, "addr": name, "type": "logic"} for name in ("src", "sink")]
    members += [process("src", "d", True), process("sink", "src")]
    ast = {"design": {"members": [{"kind": "Instance", "name": "top", "body": {"members": members}}]}}
    config = {"clock_domains": [{"clock": "clk", "reset": "rst", "reset_polarity": "active_high"}]}
    design = load_design(ast, "top", config)
    assert design.registers["sink"].synchronous_reset == "rst"
    assert not design.registers["sink"].reset
    result = run_checks(design, config)
    checks = {c["id"]: c for c in result["checks"]}
    assert result["reset_type_counts"]["synchronous"] == 1
    assert checks["RDC-009"]["findings"][0]["destination_reset_type"] == "synchronous"
    assert not checks["RDC-010"]["findings"]
    assert not load_design(ast, "top").registers["sink"].synchronous_reset


def test_declared_clock_is_not_a_reset_signal():
    """Flag explicit misuse of a clock input as reset independently of other intent."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b"})
    design.registers["q"] = Register("q", "a", "b", "posedge", "posedge", "top.sv", 1, frozenset())
    config = {"clock_domains": [{"clock": "clk_a"}, {"clock": "clk_b"}]}
    checks = {c["id"]: c for c in run_checks(design, config)["checks"]}
    assert checks["RDC-004"]["status"] == "FAIL"


def test_explicit_async_reset_driver_clock_conflict():
    """Distinguish a known direct cross-clock reset driver from unknown intent."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b"})
    design.registers["rst"] = Register("rst", "a", "", "posedge", "", "top.sv", 1, frozenset())
    design.registers["q"] = Register("q", "b", "rst", "posedge", "posedge", "top.sv", 2, frozenset())
    config = {"clock_relationships": [{"clocks": ["clk_a", "clk_b"], "relation": "asynchronous"}]}
    checks = {c["id"]: c for c in run_checks(design, config)["checks"]}
    assert checks["RDC-006"]["status"] == "FAIL"
    checks = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert checks["RDC-006"]["status"] == "REVIEW"


def test_observed_polarity_can_pass_without_global_pass():
    """Keep the observed polarity comparison separate from unrelated data coverage gaps."""
    design = Design(inputs={"c": "clk", "r": "rst_n"})
    design.registers["q"] = Register("q", "c", "r", "posedge", "negedge", "a.sv", 1, frozenset())
    design.limitations.add("Opaque data expression")
    config = {"clock_domains": [{"clock": "clk", "reset": "rst_n", "reset_polarity": "active_low"}]}
    result = run_checks(design, config)
    observed = next(c for c in result["checks"] if c["id"] == "RDC-002")
    assert observed["status"] == "PASS" and observed["coverage"] == "PARTIAL"
    assert observed["coverage_scope"] == "OBSERVED_DECLARED_RESET_EVENTS"
    assert result["technical_status"] == "REVIEW"


def test_reset_reconvergence_checks_receiving_lanes():
    """Independent receiving lanes must not be reported as a shared data cone."""
    design = Design(inputs={"c": "clk", "ra": "rst_a", "rb": "rst_b"})
    for name, reset, reads in (("a", "ra", ()), ("b", "rb", ()), ("out", "", ("a", "b"))):
        design.registers[name] = Register(name, "c", reset, "posedge", "posedge" if reset else "",
                                          "top.sv", 1, frozenset(reads))
    design.register_lane_reads["out"] = {0: {("a", None)}, 1: {("b", None)}}
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert not observed["RDC-011"]["findings"]
    design.register_lane_reads["out"][0].add(("b", None))
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert observed["RDC-011"]["findings"][0]["receiving_lanes"] == [0]
    # An opaque write could affect every lane and must not hide convergence.
    design.register_lane_reads["out"] = {0: {("a", None)}, None: {("b", None)}}
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert observed["RDC-011"]["findings"][0]["receiving_lanes"] == [0]


def test_unresolved_reset_count_and_combinational_reset_inventory():
    """Group the shared reset logic while counting unresolved reset origins honestly."""
    design = Design(inputs={"clk": "clk", "r": "rst_n", "en": "enable"})
    design.links["gated"].update({"r", "en"})
    design.combinational.add("gated")
    design.event_logic["gated"] = "GATE"
    for name in ("a", "b"):
        design.registers[name] = Register(name, "clk", "gated", "posedge", "negedge", "top.sv", 1, frozenset())
    result = run_checks(design, {"clock_domains": [{"clock": "clk", "reset": "rst_n"}]})
    assert result["reset_type_counts"]["unresolved"] == 2
    item, = next(c["findings"] for c in result["checks"] if c["id"] == "RDC-012")
    assert item["logic_shapes"] == ["GATE"] and item["receivers"] == ["a", "b"]
    assert item["declared_event_inputs"] == ["rst_n"] and item["other_boundary_inputs"] == ["enable"]


def test_observed_reset_scope_pass_remains_partial():
    """A resolved observed reset inventory does not certify opaque data paths."""
    design = Design(inputs={"c": "clk", "r": "rst_n"})
    design.registers["q"] = Register("q", "c", "r", "posedge", "negedge", "top.sv", 1, frozenset())
    design.limitations.add("Opaque data expression")
    result = run_checks(design, {"clock_domains": [{"clock": "clk", "reset": "rst_n"}]})
    checks = {c["id"]: c for c in result["checks"]}
    for key in ("RDC-001", "RDC-003"):
        assert checks[key]["status"] == "PASS" and checks[key]["coverage"] == "PARTIAL"
        assert checks[key]["coverage_scope"] == "OBSERVED_REGISTER_RESET_EVENTS"
    assert result["technical_status"] == "REVIEW"


def test_isolation_controls_belong_to_crossing_write():
    """An unrelated guarded write does not establish a control on a source-data crossing."""
    from flexsoc.tasks.dv.rtl.crossing.design import DataWrite
    design = Design(inputs={"a": "clk_a", "b": "clk_b", "ra": "rst_a", "rb": "rst_b"})
    design.registers["src"] = Register("src", "a", "ra", "posedge", "posedge", "top.sv", 1, frozenset())
    design.registers["ctrl"] = Register("ctrl", "b", "rb", "posedge", "posedge", "top.sv", 2, frozenset())
    design.registers["dst"] = Register("dst", "b", "rb", "posedge", "posedge", "top.sv", 3, frozenset({"src", "ctrl"}))
    design.register_controls["dst"] = {("ctrl", None)}
    data = DataWrite(frozenset({("src", None)}), ())
    other = DataWrite(frozenset({("other", None)}), (), frozenset({("ctrl", None)}))
    design.register_writes["dst"] = [data, other]
    result = run_checks(design, {})
    item = next(f for c in result["checks"] if c["id"] == "RDC-015" for f in c["findings"])
    assert item["control_registers"] == []
    design.register_writes["dst"] = [DataWrite(data.reads, (), frozenset({("ctrl", None)})), other]
    result = run_checks(design, {})
    item = next(f for c in result["checks"] if c["id"] == "RDC-015" for f in c["findings"])
    assert item["control_registers"] == ["ctrl"]


def test_coordinated_reset_contract_never_waives_data_crossing():
    """Authored reset groups annotate rather than suppress independent-reset hazards."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b", "ra": "rst_a_n", "rb": "rst_b_n"})
    design.registers["source"] = Register("source", "a", "ra", "posedge", "negedge", "top.sv", 1, frozenset())
    design.registers["destination"] = Register("destination", "b", "rb", "posedge", "negedge", "top.sv", 2, frozenset({"source"}))
    config = {"reset_groups": [["rst_a_n", "rst_b_n"]]}
    result = run_checks(design, config)
    item, = next(c for c in result["checks"] if c["id"] == "RDC-009")["findings"]
    assert item["assessment"] == "REVIEW" and item["reset_relationship"] == "COORDINATED_EPOCH"
    assert item["obligation_status"] == "OPEN" and item["review_reason"] == "COORDINATED_RESET_CONTRACT"
    assert item["rtl_trace"]["configuration_reference"] == ".fx/settings.json"


def test_generated_reset_identity_does_not_merge_independent_release_chains():
    """Normalize exact assertion aliases while preserving distinct gates and release lanes."""
    from flexsoc.tasks.dv.rtl.rdc.checks import reset_domain

    design = Design(inputs={"c": "clk", "r": "rst_n", "p": "phy_rst"},
                    types={name: "logic" for name in ("c", "r", "p", "gate", "alias", "other", "local_a", "local_b")},
                    names={name: name for name in ("gate", "alias", "other", "local_a", "local_b")})
    for gate in ("gate", "other"):
        design.links[gate].update({"r", "p"})
        design.combinational.add(gate)
        design.event_logic[gate] = "GATE"
    design.links["alias"].add("gate")
    design.aliases["alias"].add("gate")
    assert reset_domain(design, "alias", "posedge") == ("gate", "posedge")
    assert reset_domain(design, "other", "posedge") == ("other", "posedge")
    design.inverted.add(("alias", "gate"))
    assert reset_domain(design, "alias", "negedge") == ("gate", "posedge")
    for name in ("local_a", "local_b"):
        design.registers[name] = Register(name, "c", "gate", "posedge", "posedge", "probe.sv", 1, frozenset())
    assert reset_domain(design, "local_a", "posedge") != reset_domain(design, "local_b", "posedge")
    design.ambiguous_event_wires.add("gate")
    assert reset_domain(design, "alias", "negedge") == ("", "")


def test_generated_reset_fanin_must_be_declared_and_complete():
    """A known gate identity does not waive unknown roots or assertion timing."""
    from flexsoc.tasks.dv.rtl.rdc.checks import check_domains

    design = Design(inputs={"r": "rst_n", "p": "phy_rst", "c": "clk"},
                    types={name: "logic" for name in ("c", "r", "p", "gate", "unknown")},
                    names={"gate": "top.gate"})
    design.links["gate"].update({"r", "p"})
    design.event_logic["gate"] = "GATE"
    design.combinational.add("gate")
    design.registers["q"] = Register("q", "c", "gate", "posedge", "posedge", "probe.sv", 1, frozenset())
    config = {"clock_domains": [{"clock": "clk", "reset": "rst_n"}, {"clock": "clk", "reset": "phy_rst"}]}
    assert not check_domains(design, config)
    observed = {c["id"]: c for c in run_checks(design, config)["checks"]}
    assert observed["RDC-012"]["findings"][0]["status"] == "REVIEW"
    assert observed["RDC-013"]["findings"][0]["status"] == "REVIEW"
    assert check_domains(design, {"clock_domains": config["clock_domains"][:1]})
    design.links["gate"].add("unknown")
    assert check_domains(design, config)
    design.links["unknown"].add("gate")
    design.aliases["unknown"].add("gate")
    assert check_domains(design, config)


def test_shared_control_diagnostics_preserve_every_receiving_association():
    """Shared controls are screened once per receiver, not once per data launch."""
    from flexsoc.tasks.dv.rtl.crossing.design import SourceLocation
    from flexsoc.tasks.dv.rtl.rdc.checks import ResetCrossing, check_isolation_controls

    design = Design(inputs={"clk": "clk", "other": "other", "rst": "rst_n", "en": "enable"})
    for index in range(8):
        name = f"src{index}"
        design.registers[name] = Register(name, "clk", "rst", "posedge", "negedge", "a.sv", index + 1, frozenset())
    design.registers["ctrl"] = Register("ctrl", "other", "rst", "posedge", "negedge", "a.sv", 9, frozenset())
    design.source_locations["ctrl"].add(SourceLocation("a.sv", 9, 10, 2, 8, "register_assignment"))
    crossings = []
    for index in range(2):
        dst = f"dst{index}"
        design.registers[dst] = Register(dst, "clk", "", "posedge", "", "b.sv", index + 1,
                                         frozenset(f"src{i}" for i in range(8)))
        design.register_controls[dst] = {("ctrl", None), ("en", None)}
        crossings.extend(ResetCrossing(f"src{i}", dst, ("rst", "negedge"), ("", ""), True) for i in range(8))
    isolation, consistency, polarity = check_isolation_controls(design, crossings)
    assert len(isolation) == 16 and not polarity
    assert [(item["destination"]["name"], item.get("port", item.get("source", {}).get("name")))
            for item in consistency] == [("dst0", "ctrl"), ("dst0", "enable"), ("dst1", "ctrl"), ("dst1", "enable")]
    assert all(item["control_registers"] == ["ctrl"] and item["control_inputs"] == ["enable"] for item in isolation)
    result = run_checks(design, {})
    refs = [ref for check in result["checks"] for item in check["findings"]
            for ref in item["rtl_trace"]["locations"]
            if ref["signal"] == "ctrl" and ref["role"] == "register_assignment"]
    assert len(refs) > 16
    assert all(ref == {"signal": "ctrl", "role": "register_assignment", "file": "a.sv", "line": 9,
                       "end_line": 10, "column": 2, "end_column": 8} for ref in refs)
    assert all(ref is refs[0] for ref in refs)
