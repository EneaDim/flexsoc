"""Check direct boundary contracts without pretending to execute native RTL."""
import json
from types import SimpleNamespace

import pytest

from flexsoc.tasks.config.config import Configuration, ConfigRequest, ConfigTask
from flexsoc.tasks.design.rtl.graph.clock_reset import (
    clockless_ast_issue, clockless_structure_issue, require_clockless_graph,
)
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES, rtl_top_path
from flexsoc.tasks.design.rtl.sdc.sdc import SdcRequest, SdcTask
from flexsoc.tasks.dv.rtl.crossing.design import Design
from flexsoc.tasks.dv.rtl.crossing.structural import load_design
from flexsoc.tasks.dv.rtl.functional.tests import Scenario, StreamExpectation, Testbench as Bench
from flexsoc.tasks.syn.syn import mapping_period


def test_direct_scope_is_not_an_ip_bus(tmp_path):
    """Only an explicitly authored, CSR-free top permits an empty clock list."""
    config = {"name": "adder", "rtl_core": {"file": "math/adder.sv", "module": "adder"},
              "csr_banks": {}, "clock_domains": []}
    Configuration(tmp_path).check(config)
    assert rtl_top_path(tmp_path, config, "direct") == tmp_path / "design/rtl/core/math/adder.sv"
    assert "direct" not in IP_INTERFACES
    with pytest.raises(ValueError):
        Configuration(tmp_path).check({**config, "rtl_core": {"file": "math/adder.sv", "module": "core"}})
    with pytest.raises(ValueError):
        rtl_top_path(tmp_path, config, "reg_iface")


def test_clockless_requires_observed_acyclic_logic():
    """An empty clock configuration is not proof of combinational behavior."""
    graph = SimpleNamespace(events=(), unresolved_events=())
    assert not clockless_ast_issue({"kind": "ContinuousAssign"}, graph)
    assert clockless_ast_issue({"kind": "ProceduralBlock"}, graph)
    assert clockless_ast_issue({}, SimpleNamespace(events=[{}], unresolved_events=()))
    design = Design(outputs={"y"}, links={"y": {"a"}}, connected_regions={"y": {None}})
    assert not clockless_structure_issue(design)
    design.links["a"] = {"y"}
    assert "acyclic" in clockless_structure_issue(design)
    design.links.clear()
    design.connected_regions.clear()
    assert "output drivers" in clockless_structure_issue(design)


def test_explicit_mapping_budget():
    """ABC receives a residual timing budget, not an imaginary DUT clock."""
    config = {"clock_domains": [], "sdc_defaults": {"clock_period_ns": 10,
              "input_delay_ns": 2, "output_delay_ns": 3}}
    assert mapping_period(config) == 5
    config["sdc_defaults"]["output_delay_ns"] = 8
    with pytest.raises(ValueError):
        mapping_period(config)


async def sequence(tb):
    """An authored direct sequence can run without a handshake or CSR."""
    await tb.drive_pins("in", {"a": 3})
    await tb.sample_pins("out", settle_ps=1000)


def test_direct_pin_format_and_expectations():
    """Verify actual handle width and an independent output policy before simulation."""
    case = Scenario("raw", sequence, inputs={"in": ({"a": 3},)},
                    expected={"out": (StreamExpectation(({"y": 9},)),)})
    bench = Bench(SimpleNamespace(a=[0] * 8, y=[0] * 8), case, inputs=("a",), outputs=("y",))
    fmt = {"width": 8, "signed": False}
    bench.add_pins("in", direction="input", clock=None, fields={"a": "a"}, formats={"a": fmt})
    with pytest.raises(ValueError, match="width differs"):
        bench.add_pins("out", direction="output", clock=None, fields={"y": "y"},
                       formats={"y": {**fmt, "width": 7}})
    bench.add_pins("out", direction="output", clock=None, fields={"y": "y"}, formats={"y": fmt})
    bench.validate()
    with pytest.raises(ValueError, match="gap policy"):
        bench.validate_expectation("out", StreamExpectation(({"y": 9},), contiguous=True))


@pytest.fixture
def clockless_input(tmp_path):
    """Prepare controlled AST data for component tests, not native execution evidence."""

    def named(symbol):
        """Represent an elaborated scalar signal reference."""
        return {"kind": "NamedValue", "symbol": symbol, "type": "logic"}

    members = [
        {"kind": "Port", "name": "a_i", "direction": "In", "internalSymbol": "1 a_i", "type": "logic"},
        {"kind": "Port", "name": "y_o", "direction": "Out", "internalSymbol": "2 y_o", "type": "logic"},
        {"kind": "Net", "name": "data", "addr": 3, "type": "logic",
         "netType": {"kind": "NetType", "name": "wire"}, "initializer": named("1 a_i")},
        {"kind": "ContinuousAssign", "assignment": {"kind": "Assignment",
         "left": named("2 y_o"), "right": named("3 data")}},
    ]
    document = {"design": {"members": [{"kind": "Instance", "name": "demo",
                                         "body": {"members": members}}]}}
    path = tmp_path / "ast.json"
    path.write_text(json.dumps(document))
    ports = ({"name": "a_i", "direction": "input", "role": "data"},
             {"name": "y_o", "direction": "output", "role": "data"})
    graph = SimpleNamespace(top="demo", ast=path, ports=ports, events=(), unresolved_events=())
    config = {"name": "demo", "clock_domains": [], "sdc_defaults": {
        "clock_period_ns": 100, "input_delay_ns": 1, "output_delay_ns": 1}}
    return document, graph, config


def test_clockless_extracted_net_and_sdc(tmp_path, clockless_input):
    """Generate and resolve a virtual clock for observed combinational wiring."""
    from flexsoc.tasks.dv.rtl.cdc.checks import run_checks as cdc_checks
    from flexsoc.tasks.dv.rtl.rdc.checks import run_checks as rdc_checks
    from flexsoc.tasks.dv.rtl.dft.checks import run_checks as dft_checks
    from flexsoc.tasks.dv.rtl.crossing.sdc import attach_sdc_result, bind_clock_intent, resolve_sdc

    document, graph, config = clockless_input
    run = tmp_path / "run"
    ConfigTask(ConfigRequest("init", run, {"name": "demo"})).run()
    task = SdcTask(SdcRequest("summary", run, "direct"))
    require_clockless_graph(graph, config)
    content, _, issues, coverage = task.generate(config, graph)
    assert "create_clock -name {virtual_io} -period 100" in content
    assert "set_input_delay -clock {virtual_io} -max 1 [get_ports {a_i}]" in content
    assert "set_output_delay -clock {virtual_io} -max 1 [get_ports {y_o}]" in content
    assert not issues
    assert coverage["unresolved_ports"] == 0

    ordinary = load_design(document, graph.top, config)
    assert ordinary.limitations == {"No sequential register endpoints observed; complete coverage not established"}
    design = load_design(document, graph.top, config, clockless_candidate=True)
    assert not clockless_structure_issue(design)
    assert design.links == {"3": {"1"}, "2": {"3"}}
    effective, details = bind_clock_intent(resolve_sdc(content, document, graph.top), design, config)
    assert details["bindings"] == [{"clock": "virtual_io", "domain": None, "status": "VIRTUAL"}]
    for check in (cdc_checks, rdc_checks):
        report = check(design, effective, graph.ports, clockless=True)
        attach_sdc_result(report, details, design)
        assert report["technical_status"] == "PASS"
        assert not report["limitations"]
        assert any(row["coverage"] == "NOT_APPLICABLE" for row in report["checks"])
    report = dft_checks(design, details)
    assert report["technical_status"] == "PASS"
    assert all(row["coverage"] == "NOT_APPLICABLE" for row in report["checks"])
    assert dft_checks(design)["technical_status"] == "REVIEW"


@pytest.mark.parametrize("defect,diagnostic", [
    ("variable_initializer", "complete non-sequential"),
    ("multiple_drivers", "complete non-sequential"),
    ("cycle", "acyclic"),
    ("undriven_output", "output drivers"),
    ("procedural", "continuous-assignment"),
    ("unresolved_event", "unresolved events"),
])
def test_clockless_extraction_rejects_incomplete_evidence(clockless_input, defect, diagnostic):
    """Preserve rejection of unsupported or incomplete structural observations."""
    from copy import deepcopy

    document, graph, config = clockless_input
    members = document["design"]["members"][0]["body"]["members"]
    if defect == "variable_initializer":
        members[2]["kind"] = "Variable"
        members[2].pop("netType")
    elif defect == "multiple_drivers":
        members.append(deepcopy(members[3]))
    elif defect == "cycle":
        members[2]["initializer"]["symbol"] = "2 y_o"
    elif defect == "undriven_output":
        members.pop()
    elif defect == "procedural":
        members.append({"kind": "ProceduralBlock", "procedureKind": "AlwaysComb"})
    elif defect == "unresolved_event":
        graph.unresolved_events = ({"reason": "unknown event"},)
    graph.ast.write_text(json.dumps(document))
    with pytest.raises(ValueError, match=diagnostic):
        require_clockless_graph(graph, config)
