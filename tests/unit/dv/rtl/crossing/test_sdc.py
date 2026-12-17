"""Exercise bounded SDC parsing with authored elaborated object facts."""

from copy import deepcopy
from dataclasses import asdict
import json
from types import SimpleNamespace

import pytest

from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
from flexsoc.tasks.design.rtl.sdc.sdc import SdcRequest, SdcTask
from flexsoc.tasks.dv.rtl.crossing.sdc import collect_objects, resolve_objects, resolve_sdc


def port(name, addr, direction="In"):
    """Describe a Slang port with an internal symbol distinct from its port address."""
    return {"kind": "Port", "name": name, "addr": addr + 1000,
            "internalSymbol": f"{addr} {name}", "direction": direction}


def instance(name, addr, *members):
    """Describe an elaborated instance, not a native-tool execution result."""
    return {"kind": "Instance", "name": name, "addr": addr,
            "body": {"members": list(members)}}


@pytest.fixture
def ast():
    """Supply distinct objects and active/inactive scopes with explicit identities."""
    return {"design": {"members": [instance("top", 1,
        port("ca", 10), port("cb", 11), port("data", 12), port("out", 13, "Out"),
        {"kind": "Variable", "name": "internal", "addr": 14},
        instance("u_div", 20, port("clk_i", 21), port("clk_o", 22, "Out")),
        {"kind": "GenerateBlockArray", "name": "lanes", "members": [
            {"kind": "GenerateBlock", "constructIndex": 0, "members": [
                instance("u", 30, port("clk", 31))]},
            {"kind": "GenerateBlock", "constructIndex": 1, "isUninstantiated": True,
             "members": [instance("u", 40, port("clk", 41))]},
        ]},
        instance("escaped.name", 50, port("clk", 51)),
    )]}}


CLOCKS = """create_clock -name A -period 10 -waveform {0 4} [get_ports ca]
create_clock -name B -period 8 [get_ports {cb}]
"""


@pytest.mark.component
def test_resolved_clock_intent(ast):
    """Keep physical identities, clock names, virtual clocks, and timing intent distinct."""
    original = deepcopy(ast)
    content = CLOCKS + """# Virtual timing reference, not a physical clock
create_clock -name EXT -period 20
create_generated_clock -name DIV -source [get_ports ca] -master_clock A \\
    -divide_by 2 -invert [get_pins {u_div/clk_o}]
set_clock_groups -asynchronous \\
    -group [get_clocks {A DIV}] -group {B EXT}
set_input_delay -clock EXT -min -0.5 [get_ports data]
set_input_delay -clock [get_clocks EXT] -max 2 [get_ports data]
set_output_delay -clock B 1 [get_ports out]
set_clock_uncertainty .1 [get_clocks A]
set_input_transition 0.2 [get_ports data]
set_load 1e-1 [get_ports out]
"""
    result = resolve_sdc(content, ast, "top")
    a, b, ext, div = result.clocks
    assert (a.name, a.target.name, a.target.symbol, a.period, a.waveform) == (
        "A", "ca", "10", 10, (0, 4))
    assert (b.name, b.target.symbol) == ("B", "11")
    assert ext.target is None and ext.period == 20
    assert (div.target.kind, div.target.name, div.target.symbol) == ("pin", "u_div/clk_o", "22")
    assert div.source.symbol == "10" and div.master == "A"
    assert div.period is None and div.divide_by == 2 and div.invert
    assert div.line == 5
    assert result.groups[0].groups == (("A", "DIV"), ("B", "EXT"))
    assert [(d.direction, d.clock, d.bound, d.delay, d.ports[0].symbol) for d in result.delays] == [
        ("input", "EXT", "min", -0.5, "12"), ("input", "EXT", "max", 2, "12"),
        ("output", "B", "both", 1, "13")]
    assert [s.command for s in result.sta_only] == [
        "set_clock_uncertainty", "set_input_transition", "set_load"]
    assert result.sta_only[0].targets[0].kind == "clock"
    assert ast == original
    assert json.loads(json.dumps(asdict(result)))["clocks"][3]["name"] == "DIV"


@pytest.mark.component
def test_exact_object_namespaces(ast):
    """Resolve observed ports, pins and cells without guessing internal or escaped names."""
    objects = collect_objects(ast, "top")
    assert resolve_objects("get_ports", ("ca",), objects, {})[0].symbol == "10"
    assert resolve_objects("get_pins", ("lanes[0]/u/clk",), objects, {})[0].symbol == "31"
    assert resolve_objects("get_cells", ("u_div", "lanes[0]/u"), objects, {})[1].symbol == "30"
    for selector, name in [("get_ports", "internal"), ("get_pins", "u_div/internal"),
                           ("get_pins", "lanes[1]/u/clk"), ("get_pins", "escaped/name/clk"),
                           ("get_cells", "top"), ("get_clocks", "ca")]:
        with pytest.raises(ValueError, match="unresolved"):
            resolve_objects(selector, (name,), objects, {})
    clock, = resolve_sdc("create_clock -period 4 [get_pins {lanes[0]/u/clk}]", ast, "top").clocks
    assert clock.target.symbol == "31"


@pytest.mark.component
def test_ambiguity_and_missing_identity(ast):
    """Do not choose a first matching port or substitute a Port node address."""
    members = ast["design"]["members"][0]["body"]["members"]
    members.append(port("ca", 60))
    members.append({"kind": "Port", "name": "unbound", "addr": 70, "direction": "In"})
    with pytest.raises(ValueError, match="SDC line 1: ambiguous get_ports"):
        resolve_sdc("create_clock -period 1 [get_ports ca]", ast, "top")
    with pytest.raises(ValueError, match="unresolved get_ports"):
        resolve_sdc("create_clock -period 1 [get_ports unbound]", ast, "top")
    with pytest.raises(ValueError, match="missing unique elaborated top"):
        resolve_sdc("", ast, "missing")


@pytest.mark.component
@pytest.mark.parametrize("command, message", [
    ("source /tmp/script.tcl", "unsupported command"),
    ("set x 10", "unsupported command"),
    ("create_clock -period $x [get_ports ca]", "unsupported Tcl syntax"),
    ("create_clock -period [exec touch marker] [get_ports ca]", "finite number"),
    ("create_clock -period 5 [get_ports [glob *]]", "unsupported Tcl syntax"),
    ("create_clock -period 5 [get_ports {c*}]", "exact literal object"),
    ("create_clock -period 5 [get_ports -regexp ca]", "unsupported selector"),
    ("create_clock -period 5 [get_ports {ca cb}]", "exactly one object"),
    ("create_clock -period 5 [get_ports ca] ; puts hello", "unsupported Tcl syntax"),
    ("create_clock -period 5 [get_ports ca] # inline", "unsupported Tcl syntax"),
    ("create_clock -period 5 [get_ports ca", "unsupported Tcl syntax"),
    ("create_clock -period 5 [get_ports {ca}x]", "unsupported Tcl syntax"),
    ("create_clock -period 0 [get_ports data]", "positive"),
    ("create_clock -period 1e999 [get_ports data]", "finite number"),
    ("create_clock -period 5 -waveform {0 6} [get_ports data]", "waveform"),
    ("create_clock -period 5", "missing required option -name"),
    ("create_clock -name A -period 5", "duplicate clock declaration"),
    ("create_clock -name C -period 5 [get_ports ca]", "multiple clocks"),
    ("create_clock -add -name C -period 5 [get_ports ca]", "unsupported option -add"),
    ("create_clock -period 5 -period 6 [get_ports data]", "duplicate option"),
    ("create_clock -period 5 [get_ports missing]", "unresolved get_ports"),
    ("create_clock -period 5 [get_cells u_div]", "unexpected or unsupported selector"),
    ("create_generated_clock -name D -source [get_ports ca] -divide_by 0 [get_pins u_div/clk_o]", "positive integer"),
    ("create_generated_clock -name D -source [get_ports ca] -divide_by 2 -multiply_by 3 [get_pins u_div/clk_o]", "one generated-clock"),
    ("create_generated_clock -name D -source [get_ports data] -divide_by 2 [get_ports data]", "identical"),
    ("create_generated_clock -name D -source [get_ports ca] -master_clock missing -divide_by 2 [get_pins u_div/clk_o]", "unresolved get_clocks"),
    ("set_clock_groups -asynchronous -group A -group {A B}", "overlapping"),
    ("set_clock_groups -asynchronous -group A", "at least two"),
    ("set_clock_groups -asynchronous -group A -group missing", "unresolved get_clocks"),
    ("set_clock_groups -logically_exclusive -asynchronous -group A -group B", "one group relationship"),
    ("set_input_delay -clock missing 1 [get_ports data]", "unresolved get_clocks"),
    ("set_input_delay -clock A 1 [get_ports out]", "wrong direction"),
    ("set_output_delay -clock A -min -max 1 [get_ports out]", "at most one"),
    ("set_input_delay -clock A -add_delay 1 [get_ports data]", "unsupported option"),
    ("set_load 1 [get_ports missing]", "unresolved get_ports"),
    ("set_load 1 [exec touch marker]", "unsupported selector"),
    ("set_false_path -from [get_clocks A]", "missing required option -to"),
    ("set_false_path -from [get_ports ca] -to [get_clocks B]", "unsupported selector"),
    ("set_multicycle_path -setup -hold 2 -from [get_clocks A] -to [get_clocks B]", "compatible flags"),
    ("set_max_delay -1 -from [get_clocks A] -to [get_clocks B]", "nonnegative"),
    ("set_case_analysis 2 [get_ports data]", "literal 0 or 1"),
])
def test_reject_incomplete_or_unsupported_constraints(ast, command, message):
    """Fail closed with the originating line, including for unsafe Tcl constructs."""
    with pytest.raises(ValueError, match=f"SDC line 3: .*{message}"):
        resolve_sdc(CLOCKS + command, ast, "top")


@pytest.mark.component
@pytest.mark.parametrize("suffix, message", [
    ("set_input_delay -clock A 2 [get_ports data]", "overlapping delay"),
    ("set_input_delay -clock B -max 2 [get_ports data]", "conflicting delay reference"),
])
def test_conflicting_delay_declarations(ast, suffix, message):
    """Reject timing declaration overlap instead of silently adopting the last declaration."""
    with pytest.raises(ValueError, match=message):
        resolve_sdc(CLOCKS + "set_input_delay -clock A -min 0 [get_ports data]\n" + suffix,
                    ast, "top")


@pytest.mark.component
def test_generated_sdc_template(ast, tmp_path):
    """Consume actual generated template content, including the STA-only directives."""
    graph = SimpleNamespace(top="top", ports=(
        {"name": "ca", "direction": "input", "role": "clock-candidate"},
        {"name": "cb", "direction": "input", "role": "clock-candidate"},
        {"name": "data", "direction": "input", "role": "data", "io_clock_complete": True,
         "io_clock_sources": ["ca"]},
        {"name": "out", "direction": "output", "role": "data", "io_clock_complete": True,
         "io_clock_sources": ["cb"]},
    ), events=())
    config = {"name": "top", "clock_domains": [
        {"name": "a", "clock": "ca", "period_ns": 8.0},
        {"name": "b", "clock": "cb", "period_ns": 6.0}],
        "clock_relationships": [{"clocks": ["ca", "cb"], "relation": "asynchronous"}]}
    ConfigTask(ConfigRequest("init", tmp_path, {"name": "top"})).run()
    task = SdcTask(SdcRequest("summary", tmp_path))
    content, _, _, _ = task.generate(config, graph)
    result = resolve_sdc(content, ast, "top")
    assert [clock.name for clock in result.clocks] == ["ca", "cb"]
    assert result.groups[0].groups == (("ca",), ("cb",))
    assert len(result.delays) == 4
    assert [item.command for item in result.sta_only] == [
        "set_clock_uncertainty", "set_clock_uncertainty", "set_input_transition", "set_load"]


@pytest.mark.component
def test_literal_continuations_and_no_execution(ast, tmp_path):
    """Handle generated SDC line endings and never run an embedded external command."""
    marker = tmp_path / "must-not-exist"
    with pytest.raises(ValueError):
        resolve_sdc(f"create_clock -period [exec touch {marker}] [get_ports ca]", ast, "top")
    assert not marker.exists()
    result = resolve_sdc('# comment \\\r\nignored comment\r\ncreate_clock -name "A" \\\r\n'
                         '-period 10 [get_ports "ca"]\r\n', ast, "top")
    assert result.clocks[0].line == 3 and result.clocks[0].name == "A"
    with pytest.raises(ValueError, match="unfinished continuation"):
        resolve_sdc("create_clock \\", ast, "top")


@pytest.mark.component
def test_virtual_clock_cannot_be_physical_master(ast):
    """Keep a virtual timing reference separate from physical clock ancestry."""
    content = """create_clock -name EXT -period 10
create_generated_clock -name DIV -source [get_ports ca] -master_clock EXT -multiply_by 2 [get_pins u_div/clk_o]
"""
    with pytest.raises(ValueError, match="virtual clock cannot be the physical master"):
        resolve_sdc(content, ast, "top")


def test_bound_async_intent_preserves_unprotected_crossing(ast):
    """Apply authored asynchronous intent without altering structural protection."""
    from flexsoc.tasks.dv.rtl.cdc.checks import run_checks
    from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
    from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent

    design = Design(inputs={"10": "ca", "11": "cb", "12": "data"})
    design.registers["launch"] = Register(
        "top.launch", "10", "", "posedge", "", "probe.sv", 1,
        frozenset({"12"}), True, "12")
    design.registers["capture"] = Register(
        "top.capture", "11", "", "posedge", "", "probe.sv", 2,
        frozenset({"launch"}), True, "launch")
    design.outputs.add("capture")
    config = {"clock_domains": [{"clock": "ca", "period_ns": 10},
                                {"clock": "cb", "period_ns": 8}]}
    original = deepcopy(config)
    constraints = resolve_sdc(CLOCKS + "set_clock_groups -asynchronous -group A -group B", ast, "top")
    effective, details = bind_clock_intent(constraints, design, config)
    assert config == original
    assert effective["clock_relationships"] == [{"clocks": ["ca", "cb"], "relation": "asynchronous"}]
    assert [b["status"] for b in details["bindings"]] == ["BOUND_PRIMARY", "BOUND_PRIMARY"]
    assert details["relationships"][0]["status"] == "ADDED"
    checks = {c["id"]: c for c in run_checks(design, effective)["checks"]}
    crossing, = checks["CDC-004"]["findings"]
    assert crossing["assessment"] == "FAIL"
    assert crossing["protection"] == "NOT_ESTABLISHED"
    assert checks["CDC-005"]["findings"]
    assert not checks["CDC-002"]["findings"]
    _, again = bind_clock_intent(constraints, design, effective)
    assert again["relationships"][0]["status"] == "CONFIRMED"

    with pytest.raises(ValueError, match="conflict with Config relationship"):
        bind_clock_intent(constraints, design, {**config, "clock_relationships": [
            {"clocks": ["ca", "cb"], "relation": "synchronous"}]})
    with pytest.raises(ValueError, match="conflicts with Config.*period"):
        bind_clock_intent(constraints, design, {"clock_domains": [{"clock": "ca", "period_ns": 9}]})


def test_sdc_unresolved_and_virtual_clock_coverage(ast):
    """Never infer physical launch domains from virtual clocks or I/O delays."""
    from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
    from flexsoc.tasks.dv.rtl.crossing.sdc import attach_sdc_result, bind_clock_intent

    design = Design(inputs={"10": "ca", "11": "cb", "12": "data"})
    design.registers["q"] = Register("top.q", "10", "", "posedge", "", "probe.sv", 1,
                                     frozenset({"12"}), True, "12")
    constraints = resolve_sdc(CLOCKS + """create_clock -name EXT -period 20
set_clock_groups -asynchronous -group A -group {B EXT}
set_input_delay -clock EXT 1 [get_ports data]
""", ast, "top")
    effective, details = bind_clock_intent(constraints, design, {})
    assert effective["clock_relationships"] == []
    assert [b["status"] for b in details["bindings"]] == ["BOUND_PRIMARY", "UNRESOLVED", "VIRTUAL"]
    assert len(details["diagnostics"]) == 1
    assert all(r["status"] == "NOT_APPLIED" for r in details["relationships"])
    for original, expected in (("PASS", "REVIEW"), ("FAIL", "FAIL"), ("REVIEW", "REVIEW")):
        data = {"technical_status": original, "limitations": ["Existing limitation"]}
        local_details = deepcopy(details)
        attach_sdc_result(data, local_details, design)
        assert data["technical_status"] == expected
        assert data["limitations"] == sorted(["Existing limitation", *local_details["diagnostics"]])


def test_generated_clock_register_binding(ast):
    """Resolve an observed clocked driver without assuming the declared divide ratio."""
    from flexsoc.tasks.dv.rtl.cdc.checks import find_crossings
    from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
    from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent

    design = Design(inputs={"10": "ca", "11": "cb", "12": "data"}, names={"22": "top.u_div.clk_o"})
    design.aliases["21"].add("10")
    design.links["21"].add("10")
    for ident, clock, reads in (("22", "10", {"22"}), ("launch", "10", {"12"}),
                                ("capture", "22", {"launch"}), ("other", "11", {"capture"})):
        design.registers[ident] = Register(design.names.get(ident, f"top.{ident}"), clock, "",
                                           "posedge", "", "probe.sv", 1, frozenset(reads), True)
    text = CLOCKS + """create_generated_clock -name DIV -source [get_pins u_div/clk_i] \\
    -master_clock A -divide_by 2 [get_pins u_div/clk_o]
set_clock_groups -asynchronous -group DIV -group B
"""
    constraints = resolve_sdc(text, ast, "top")
    config, details = bind_clock_intent(constraints, design, {})
    generated = details["bindings"][-1]
    assert generated == {"clock": "DIV", "domain": "top.u_div.clk_o", "status": "BOUND_GENERATED_REGISTER",
                         "master": "A", "source_domain": "ca", "declared_period_ns": 20,
                         "waveform_status": "DECLARED_ONLY"}
    assert details["diagnostics"] and "waveform/ratio" in details["diagnostics"][0]
    assert config["clock_relationships"] == [{"clocks": ["cb", "top.u_div.clk_o"], "relation": "asynchronous"}]
    pairs = {(c.source, c.destination): c.relation for c in find_crossings(design, config)}
    assert pairs[("launch", "capture")] == "unspecified"
    assert pairs[("capture", "other")] == "asynchronous"
    # A declared source must agree with the explicit physical master.
    with pytest.raises(ValueError, match="does not match master"):
        bind_clock_intent(resolve_sdc(text.replace("-master_clock A", "-master_clock B"), ast, "top"), design, {})
    # Without a resolved direct clocked driver, a mux is not a generated domain.
    del design.registers["22"]
    design.links["22"] = {"10", "11"}
    design.event_logic["22"] = "MUX"
    config, details = bind_clock_intent(constraints, design, {})
    assert details["bindings"][-1]["status"] == "UNRESOLVED_GENERATED"
    assert config["clock_relationships"] == []
    assert details["relationships"][0]["status"] == "NOT_APPLIED"


@pytest.mark.parametrize("invert", [False, True])
def test_generated_clock_direct_alias(ast, invert):
    """Preserve common physical roots and normalized opposite edges."""
    from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
    from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent

    design = Design(inputs={"10": "ca", "11": "cb"})
    design.aliases["21"].add("10")
    design.links["21"].add("10")
    if invert:
        design.inverted.add(("21", "10"))
    design.registers["capture"] = Register("top.capture", "21", "", "posedge", "", "probe.sv", 1,
                                           frozenset(), True)
    design.registers["other"] = Register("top.other", "11", "", "posedge", "", "probe.sv", 2,
                                         frozenset(), True)
    text = CLOCKS + "create_generated_clock -name ALIAS -source [get_ports ca] -divide_by 1 "
    text += ("-invert " if invert else "") + "[get_pins u_div/clk_i]\n"
    config, details = bind_clock_intent(resolve_sdc(text, ast, "top"), design, {})
    assert details["bindings"][-1]["status"] == "BOUND_GENERATED_ALIAS"
    assert details["bindings"][-1]["waveform_status"] == "WIRING_ONLY"
    assert details["bindings"][-1]["master"] == "A"
    assert not details["diagnostics"] and not config["clock_relationships"]
    assert design.domain("21", "posedge") == ("ca", "negedge" if invert else "posedge")
    with pytest.raises(ValueError, match="conflicts with observed direct wiring"):
        bind_clock_intent(resolve_sdc(text.replace("-divide_by 1", "-divide_by 2"), ast, "top"), design, {})
    with pytest.raises(ValueError, match="share the observed clock root"):
        bind_clock_intent(resolve_sdc(text + "set_clock_groups -asynchronous -group A -group ALIAS", ast, "top"), design, {})


def test_stable_mode_selects_event_mux_without_removing_data_dependencies(ast):
    """Only a resolved scalar input selects a stable-mode event root."""
    from flexsoc.tasks.dv.rtl.cdc.checks import find_crossings
    from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
    from flexsoc.tasks.dv.rtl.crossing.findings import event_logic_findings
    from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent

    design = Design(inputs={"10": "ca", "11": "cb", "12": "data"}, types={"12": "logic"},
                    names={"mux": "top.mux"})
    design.event_muxes["mux"] = ("12", 1, "11", "10")
    design.event_logic["mux"] = "MUX"
    design.links["mux"] = {"10", "11", "12"}
    design.combinational.add("mux")
    for ident, clock, reads in (("launch", "10", set()), ("capture", "mux", {"launch"}),
                                ("other", "11", set())):
        design.registers[ident] = Register(ident, clock, "mux", "posedge", "negedge", "probe.sv", 1,
                                           frozenset(reads), True)
    original_links = deepcopy(design.links)
    for mode, expected_root, crossing in ((None, "", True), (0, "ca", False), (1, "cb", True),
                                           (None, "", True)):
        text = CLOCKS + (f"set_case_analysis {mode} [get_ports data]\n" if mode is not None else "")
        config, details = bind_clock_intent(resolve_sdc(text, ast, "top"), design, {})
        assert design.domain("mux", "posedge")[0] == expected_root
        assert design.domain("mux", "negedge")[0] == expected_root
        pairs = {(item.source, item.destination) for item in find_crossings(design, config)}
        assert (("launch", "capture") in pairs) is crossing
        assert design.links == original_links
        assert event_logic_findings(design, config)[0]["status"] == "REVIEW"
        assert event_logic_findings(design, config, reset=True)[0]["status"] == "REVIEW"
        assert details["mode"]["scope"] == ("UNCONSTRAINED" if mode is None else "STABLE_EVENT_MUXES")
        if mode is not None:
            assert len(details["mode"]["selected_muxes"]) == 1
            assert any("transition" in item for item in details["diagnostics"])


def test_case_alias_conflicts_and_unresolved_targets(ast):
    """Normalize inverted input aliases but never force sequential or opaque values."""
    from flexsoc.tasks.dv.rtl.crossing.design import Design
    from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent

    design = Design(inputs={"12": "data"}, types={"12": "logic", "21": "logic"})
    design.aliases["21"].add("12")
    design.links["21"].add("12")
    design.inverted.add(("21", "12"))
    with pytest.raises(ValueError, match="conflicting case values"):
        resolve_sdc("set_case_analysis 0 [get_ports data]\nset_case_analysis 1 [get_ports data]", ast, "top")
    text = "set_case_analysis 1 [get_ports data]\nset_case_analysis 1 [get_pins u_div/clk_i]"
    with pytest.raises(ValueError, match="conflicting case values at input"):
        bind_clock_intent(resolve_sdc(text, ast, "top"), design, {})
    _, details = bind_clock_intent(resolve_sdc(text.replace("1 [get_pins", "0 [get_pins"), ast, "top"), design, {})
    assert [item["input_value"] for item in details["mode"]["assignments"]] == [1, 1]
    assert details["diagnostics"] and not design.mode_event_wires
    _, details = bind_clock_intent(resolve_sdc("set_case_analysis 1 [get_pins u_div/clk_o]", ast, "top"), design, {})
    assert details["mode"]["assignments"][0]["status"] == "UNRESOLVED"
    assert details["diagnostics"] and not design.mode_event_wires


@pytest.mark.parametrize("ambiguous", [False, True])
def test_event_mux_facts_extracted_from_authored_ast(ast, ambiguous):
    """Record exact scalar mux facts only when the target has a unique driver."""
    from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent
    from flexsoc.tasks.dv.rtl.crossing.structural import load_design

    def named(symbol):
        """Create a scalar elaborated symbol reference."""
        return {"kind": "NamedValue", "type": "logic", "symbol": symbol}

    members = ast["design"]["members"][0]["body"]["members"]
    for member in members:
        if member.get("kind") == "Port":
            member["type"] = "logic"
    # Use a minimal independent top, with no opaque child bodies.
    members[:] = [m for m in members if m["kind"] == "Port"]
    for symbol in ("mux", "q"):
        members.append({"kind": "Variable", "name": symbol, "addr": symbol, "type": "logic"})
    mux = {"kind": "ConditionalOp", "type": "logic", "conditions": [{"expr": named("12")}],
           "left": named("11"), "right": named("10")}
    members.append({"kind": "ContinuousAssign", "assignment": {"kind": "Assignment",
                   "left": named("mux"), "right": mux}})
    if ambiguous:
        members.append({"kind": "ContinuousAssign", "assignment": {"kind": "Assignment",
                       "left": named("mux"), "right": named("10")}})
    members.append({"kind": "ProceduralBlock", "procedureKind": "AlwaysFF", "body": {
        "kind": "Timed", "timing": {"kind": "SignalEvent", "edge": "PosEdge", "expr": named("mux")},
        "stmt": {"kind": "Assignment", "left": named("q"), "right": named("12")}}})
    constraints = resolve_sdc("set_case_analysis 1 [get_ports data]", ast, "top")
    design = load_design(ast, "top")
    assert ("mux" in design.event_muxes) is not ambiguous
    assert design.domain("mux", "posedge") == ("", "")
    _, details = bind_clock_intent(constraints, design, {})
    assert design.domain("mux", "posedge") == (("", "") if ambiguous else ("cb", "posedge"))
    assert bool(details["mode"]["selected_muxes"]) is not ambiguous


@pytest.mark.parametrize("relation", ["asynchronous", "synchronous"])
def test_exception_audit_preserves_crossing_assessment(ast, relation):
    """Audit direction, timing cuts, and bounds against actual CDC and RDC results."""
    from flexsoc.tasks.dv.rtl.cdc.checks import run_checks as run_cdc
    from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
    from flexsoc.tasks.dv.rtl.crossing.sdc import attach_sdc_result, bind_clock_intent
    from flexsoc.tasks.dv.rtl.rdc.checks import run_checks as run_rdc

    design = Design(inputs={"10": "ca", "11": "cb", "r1": "ra", "r2": "rb", "12": "data"})
    design.registers["launch"] = Register("top.launch", "10", "r1", "posedge", "negedge", "probe.sv", 1,
                                          frozenset({"12"}), True, "12")
    design.registers["capture"] = Register("top.capture", "11", "r2", "posedge", "negedge", "probe.sv", 2,
                                           frozenset({"launch"}), True, "launch")
    design.outputs.add("capture")
    config = {"clock_relationships": [{"clocks": ["ca", "cb"], "relation": relation}],
              "clock_domains": [{"clock": "ca", "reset": "ra", "reset_polarity": "active_low"},
                                {"clock": "cb", "reset": "rb", "reset_polarity": "active_low"}]}
    text = CLOCKS + """set_false_path -from [get_clocks A] -to [get_clocks B]
set_false_path -hold -from [get_clocks B] -to [get_clocks A]
set_clock_groups -logically_exclusive -name test -group A -group B
set_clock_groups -physically_exclusive -group A -group B
set_max_delay 2 -datapath_only -from [get_clocks A] -to [get_clocks B]
set_multicycle_path 3 -setup -end -from [get_clocks A] -to [get_clocks B]
"""
    constraints = resolve_sdc(text, ast, "top")
    assert constraints.groups[0].name == "test"
    assert constraints.exceptions[2].value == 2
    assert constraints.exceptions[2].flags == ("-datapath_only",)
    assert constraints.exceptions[3].value == 3
    for run, identifier in ((run_cdc, "CDC-004"), (run_rdc, "RDC-009")):
        baseline = run(design, config)
        effective, details = bind_clock_intent(constraints, design, config)
        assert effective == config  # exclusivity does not replace Config relationships
        data = run(design, effective)
        attach_sdc_result(data, details, design)
        checks = {check["id"]: check for check in data["checks"]}
        crossing, = checks[identifier]["findings"]
        previous, = next(check["findings"] for check in baseline["checks"] if check["id"] == identifier)
        assert crossing["sdc_exception_lines"] == [3, 5, 6, 7, 8]
        assert {k: v for k, v in crossing.items() if k != "sdc_exception_lines"} == previous
        assert data["assessment_counts"] == baseline["assessment_counts"]
        audit = details["exception_audit"]
        assert audit["scope"] == "OBSERVED_CROSSING_CLOCK_PAIRS_ONLY"
        forward, reverse = audit["pairs"][:2]
        assert forward["status"] == "OBSERVED_CROSSINGS"
        assert forward["assessment_counts"] == {crossing["assessment"]: 1}
        assert reverse["status"] == "NO_OBSERVED_CROSSING"
        assert reverse["assessment_counts"] == {}
        timing_warnings = [item for item in details["diagnostics"] if "may cut checks" in item]
        assert bool(timing_warnings) is (identifier == "CDC-004" and relation == "synchronous")
        if identifier == "CDC-004" and relation == "asynchronous":
            assert crossing["assessment"] == "FAIL"
            assert data["technical_status"] == "FAIL"


def test_exception_unresolved_and_asynchronous_group_audit(ast):
    """Do not silently treat virtual or missing physical domains as empty paths."""
    from flexsoc.tasks.dv.rtl.cdc.checks import run_checks
    from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
    from flexsoc.tasks.dv.rtl.crossing.sdc import attach_sdc_result, bind_clock_intent

    design = Design(inputs={"10": "ca", "11": "cb"})
    for ident, clock, reads in (("launch", "10", set()), ("capture", "11", {"launch"}),
                                ("unknown", "opaque", {"launch"})):
        design.registers[ident] = Register(ident, clock, "", "posedge", "", "probe.sv", 1,
                                           frozenset(reads), True)
    text = CLOCKS + """create_clock -name EXT -period 20
set_clock_groups -asynchronous -group A -group B
set_false_path -from [get_clocks EXT] -to [get_clocks B]
"""
    config, details = bind_clock_intent(resolve_sdc(text, ast, "top"), design, {})
    data = run_checks(design, config)
    attach_sdc_result(data, details, design)
    assert details["exception_audit"]["unmapped_crossings"] == 1
    assert details["exception_audit"]["pairs"][-1]["status"] == "UNRESOLVED_CLOCK_BINDING"
    assert details["exception_audit"]["pairs"][0]["assessment_counts"] == {"REVIEW": 1}
    assert any("unresolved clock bindings" in text for text in data["limitations"])


def test_incomplete_event_does_not_establish_a_clock_binding(ast):
    """A partial event cannot establish SDC binding or exception coverage."""
    from flexsoc.tasks.dv.rtl.crossing.design import Design, Register
    from flexsoc.tasks.dv.rtl.crossing.sdc import attach_sdc_result, bind_clock_intent
    from flexsoc.tasks.dv.rtl.rdc.checks import run_checks

    design = Design(inputs={"10": "ca", "11": "cb", "r1": "ra", "r2": "rb"})
    design.registers["launch"] = Register("launch", "10", "r1", "posedge", "negedge", "probe.sv", 1,
                                          frozenset(), True, events_complete=False)
    design.registers["capture"] = Register("capture", "11", "r2", "posedge", "negedge", "probe.sv", 2,
                                           frozenset({"launch"}), True)
    constraints = resolve_sdc(CLOCKS + "set_false_path -from [get_clocks A] -to [get_clocks B]\n", ast, "top")
    config, details = bind_clock_intent(constraints, design, {})
    assert details["bindings"][0]["status"] == "UNRESOLVED"
    data = run_checks(design, config)
    attach_sdc_result(data, details, design)
    assert details["exception_audit"]["unmapped_crossings"] == 1
    assert details["exception_audit"]["pairs"][0]["status"] == "UNRESOLVED_CLOCK_BINDING"


@pytest.mark.parametrize("declaration", ["net", "assign", "variable", "delayed_net"])
@pytest.mark.parametrize("mode", ["mux", "gate"])
def test_declaration_event_dependencies(ast, declaration, mode):
    """Treat ordinary net declarations as continuous assignments, not variable initializers."""
    from flexsoc.tasks.dv.rtl.crossing.sdc import bind_clock_intent
    from flexsoc.tasks.dv.rtl.crossing.structural import load_design
    from flexsoc.tasks.dv.rtl.dft.checks import run_checks

    def named(symbol):
        """Create a scalar elaborated symbol reference."""
        return {"kind": "NamedValue", "type": "logic", "symbol": symbol}

    members = ast["design"]["members"][0]["body"]["members"]
    members[:] = [m for m in members if m["kind"] == "Port"]
    for member in members:
        member["type"] = "logic"
    expression = ({"kind": "ConditionalOp", "type": "logic",
                   "conditions": [{"expr": named("12")}], "left": named("11"), "right": named("10")}
                  if mode == "mux" else {"kind": "BinaryOp", "type": "logic", "op": "BinaryAnd",
                                         "left": named("11"), "right": named("12")})
    clock = {"kind": "Net", "name": "shift_clk", "addr": "100", "type": "logic",
             "netType": {"kind": "NetType", "name": "wire", "type": "logic"}}
    members.append(clock)
    if declaration == "assign":
        members.append({"kind": "ContinuousAssign", "assignment": {
            "kind": "Assignment", "left": named("100"), "right": expression}})
    else:
        clock["initializer"] = expression
        if declaration == "variable":
            clock["kind"] = "Variable"
            clock.pop("netType")
        elif declaration == "delayed_net":
            clock["delay"] = {"kind": "Delay"}
    members.append({"kind": "Variable", "name": "q", "addr": "101", "type": "logic"})
    members.append({"kind": "ProceduralBlock", "procedureKind": "AlwaysFF", "body": {
        "kind": "Timed", "timing": {"kind": "SignalEvent", "edge": "PosEdge", "expr": named("100")},
        "stmt": {"kind": "Assignment", "left": named("101"), "right": named("12")}}})
    original = deepcopy(ast)
    intent = resolve_sdc("create_clock -period 10 [get_ports cb]\nset_case_analysis 1 [get_ports data]", ast, "top")
    design = load_design(ast, "top")
    _, details = bind_clock_intent(intent, design, {})
    report = run_checks(design, details)
    assert ast == original
    if declaration in {"variable", "delayed_net"}:
        assert design.domain("100", "posedge") == ("", "")
        assert "Declaration initializer: top.shift_clk" in design.limitations
        assert report["technical_status"] == "REVIEW"
    else:
        assert design.has_combination("100")
        assert "Declaration initializer: top.shift_clk" not in design.limitations
        assert design.links["100"] == ({"10", "11", "12"} if mode == "mux" else {"11", "12"})
        assert design.domain("100", "posedge") == (("cb", "posedge") if mode == "mux" else ("", ""))
        assert report["checks"][4]["finding_count"] == (0 if mode == "mux" else 1)
