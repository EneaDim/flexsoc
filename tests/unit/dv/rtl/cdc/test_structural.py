"""Exercise authored semantic structures without pretending to run Slang."""
from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
from flexsoc.tasks.dv.rtl.crossing.structural import load_design
from flexsoc.tasks.dv.rtl.cdc.checks import run_checks


def test_clock_crossing_and_depth():
    """Detect an unprotected candidate and expose unsupported checks."""
    design = Design(inputs={"a": "clk_a", "b": "clk_b"})
    design.registers["q"] = Register("top.q", "a", "", "posedge", "", "top.sv", 1, frozenset(), True)
    design.registers["r"] = Register("top.r", "b", "", "posedge", "", "top.sv", 2, frozenset({"q"}), True, "q")
    result = run_checks(design, {"clock_domains": [{"clock": "clk_a"}, {"clock": "clk_b"}]})
    checks = {c["id"]: c for c in result["checks"]}
    assert checks["CDC-004"]["findings"][0]["source"]["name"] == "top.q"
    assert checks["CDC-005"]["status"] == "REVIEW"
    assert checks["CDC-016"]["coverage"] == "PARTIAL"
    assert not checks["CDC-016"]["findings"]
    assert checks["CDC-017"]["status"] == "NOT_RUN"
    design.registers["s"] = Register("top.s", "b", "", "posedge", "", "top.sv", 3, frozenset({"r"}), True, "r")
    result = run_checks(design, {})
    assert not next(c for c in result["checks"] if c["id"] == "CDC-005")["findings"]
    assert result["technical_status"] == "REVIEW"


def test_aliases_and_sequential_frontier():
    """Trace a combinational chain but refuse an opaque clock alias."""
    design = Design(inputs={"a": "clk_a"})
    design.links["b"].add("a")
    design.aliases["b"].add("a")
    assert design.origin("b") == "clk_a"
    design.aliases["b"].add("")
    assert design.origin("b") == ""
    design.registers["q"] = Register("q", "a", "", "posedge", "", "", 0, frozenset())
    design.links["net"].add("q")
    assert design.sources(frozenset({"net"})) == {"q"}


def test_authored_ast_assignment():
    """Use a minimal manually authored AST shape to exercise the parser."""
    def named(symbol):
        """Create a named signal reference in an authored test structure."""
        return {"kind": "NamedValue", "symbol": symbol, "type": "logic"}
    ast = {"design": {"members": [{"kind": "Instance", "name": "top", "body": {"members": [
        {"kind": "Port", "name": "clk", "direction": "In", "internalSymbol": "1 clk"},
        {"kind": "Variable", "name": "q", "addr": 2, "type": "logic"},
        {"kind": "ProceduralBlock", "procedureKind": "AlwaysFF", "source_line": 5,
         "body": {"kind": "Timed", "timing": {"kind": "SignalEvent", "edge": "PosEdge", "expr": named("1 clk")},
                  "stmt": {"kind": "Assignment", "left": named("2 q"), "right": named("3 d")}}},
    ]}}]}}
    design = load_design(ast, "top")
    assert design.registers["2"].name == "top.q"
    assert design.registers["2"].direct_data == "3"
    assert design.origin(design.registers["2"].clock) == "clk"


def test_inverted_clock_and_glitch():
    """Normalize a scalar inversion and flag a non-transparent clock path."""
    design = Design(inputs={"clk": "clk_i"})
    design.links["inv"].add("clk")
    design.aliases["inv"].add("clk")
    design.inverted.add(("inv", "clk"))
    assert design.domain("inv", "negedge") == ("clk_i", "posedge")
    design.combinational.add("gated")
    design.links["gated"].add("inv")
    design.registers["q"] = Register("q", "gated", "", "posedge", "", "top.sv", 4, frozenset())
    checks = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert checks["CDC-013"]["findings"]
    assert checks["CDC-013"]["coverage"] == "PARTIAL"


def test_inactive_generate_not_visited():
    """Ignore an inactive generate branch and preserve the active scope name."""
    def named(symbol):
        """Create a test symbol reference."""
        return {"kind": "NamedValue", "symbol": symbol, "type": "logic"}
    process = {"kind": "ProceduralBlock", "procedureKind": "AlwaysFF", "body": {
        "kind": "Timed", "timing": {"kind": "SignalEvent", "edge": "PosEdge", "expr": named("1 clk")},
        "stmt": {"kind": "Assignment", "left": named("2 q"), "right": named("3 d")}}}
    members = [{"kind": "Port", "name": "clk", "direction": "In", "internalSymbol": "1 clk"},
               {"kind": "GenerateBlock", "name": "disabled", "isUninstantiated": True, "members": [process]},
               {"kind": "GenerateBlock", "name": "enabled", "members": [
                   {"kind": "Variable", "name": "q", "addr": 2, "type": "logic"}, process]}]
    ast = {"design": {"members": [{"kind": "Instance", "name": "top", "body": {"members": members}}]}}
    design = load_design(ast, "top")
    assert len(design.registers) == 1
    assert design.registers["2"].name == "top.enabled.q"
    assert not design.limitations


def test_observed_clock_scope_pass_does_not_hide_unrelated_coverage_gaps():
    """A local event inventory is independent of unrelated data extraction limitations."""
    design = Design(inputs={"clk": "clk_i"})
    design.registers["q"] = Register("q", "clk", "", "posedge", "", "top.sv", 1, frozenset())
    design.limitations.add("Opaque data expression")
    result = run_checks(design, {"clock_domains": [{"clock": "clk_i"}]})
    checks = {c["id"]: c for c in result["checks"]}
    for key in ("CDC-001", "CDC-003"):
        assert checks[key]["status"] == "PASS" and checks[key]["coverage"] == "PARTIAL"
        assert checks[key]["coverage_scope"] == "OBSERVED_REGISTER_CLOCK_EVENTS"
    assert result["technical_status"] == "REVIEW"
    design.registers["q"] = Register("q", "unknown", "", "posedge", "", "top.sv", 1, frozenset())
    checks = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert checks["CDC-001"]["status"] == "REVIEW" and checks["CDC-003"]["status"] == "REVIEW"
