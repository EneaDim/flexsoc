"""Check that the generated RTL top retains its public port and CSR wiring."""
from scripts.run_ip_flow import FIXTURES

from flexsoc.templates.engine import templates


def test_generated_top_preserves_port_and_instance_connections():
    """Render the documented single-bank interface without dropping core pins."""
    declarations = (
        "input logic clk_i",
        "input logic rst_ni",
        "input logic [31:0] data_i",
        "output logic [31:0] data_o",
        "input demo_reg_pkg::reg_req_t reg_req_i",
        "output demo_reg_pkg::reg_rsp_t reg_rsp_o",
    )
    rendered = templates.render(
        "design/rtl/ip/top/ip_top.sv.j2",
        top="demo", core_module="demo_core",
        port_sections=[
            {"title": "Clock and reset inputs", "ports": list(declarations[:2])},
            {"title": "Functional IP inputs and outputs", "ports": list(declarations[2:4])},
            {"title": "CSR bus interfaces", "ports": list(declarations[4:])},
        ],
        port_count=len(declarations),
        banks=[{
            "block": "demo", "label": "csr", "clock": "clk_i", "reset": "rst_ni",
            "reg2hw": "reg2hw", "hw2reg": "hw2reg",
            "bus_pins": (".reg_req_i(reg_req_i)", ".reg_rsp_o(reg_rsp_o)"),
        }],
        core_pins=(".clk_i(clk_i)", ".rst_ni(rst_ni)",
                   ".reg2hw(reg2hw)", ".hw2reg(hw2reg)",
                   ".data_i(data_i)", ".data_o(data_o)"),
    )
    module_ports = rendered.split("module demo (", 1)[1].split(");", 1)[0]
    for declaration in declarations:
        assert module_ports.count(declaration) == 1
    assert "demo_reg_top u_csr_reg" in rendered
    assert "demo_core u_core" in rendered
    for signal in ("clk_i", "rst_ni", "reg2hw", "hw2reg", "data_i", "data_o"):
        assert f".{signal}({signal})" in rendered
    assert ".reg_req_i(reg_req_i)" in rendered
    assert ".reg_rsp_o(reg_rsp_o)" in rendered


def test_multiclock_fixture_has_real_synchronizers():
    """Keep multi-domain transfer logic when emitting plain editable RTL."""
    source = (FIXTURES / "multi/design/rtl/core/demo_core.sv").read_text()
    for domain in ("adc", "tx", "dsp"):
        assert f"clk_{domain}_i" in source
        assert f"rst_{domain}_ni" in source
    frontend = (FIXTURES / "multi/design/rtl/core/frontend/demo_rx_frontend.sv").read_text()
    assert frontend.count("prim_fifo_async #(") == 2
    assert frontend.count("prim_flop_2sync #(") == 2
    assert "u_gearbox" in frontend and "u_unpacker" in frontend


def test_generated_top_forwards_authored_module_parameters():
    """Core params remain overridable through the generated Top, not frozen."""
    text = "parameter bit PHY_MII_MODE = 1'b0"
    names = ("PHY_MII_MODE",)
    imports = ("import ethernet_reg_pkg::*;",)
    render = templates.render(
        "design/rtl/ip/top/ip_top.sv.j2", top="ethernet", core_module="ethernet_core",
        imports=imports, parameters=text, parameter_names=names,
        port_sections=[{"title": "Test ports", "ports": ["input logic clk_i"]}],
        port_count=1, banks=[], core_pins=[".clk_i(clk_i)"],
    )
    assert "parameter bit PHY_MII_MODE = 1'b0" in render
    assert ".PHY_MII_MODE(PHY_MII_MODE)" in render
    assert "ethernet_core #(" in render


def _cst_header(name="engine"):
    """Minimal native-CST-shaped unit fixture, not an EDA execution."""
    def token(text):
        """Represent one CST token for the pure boundary fixture."""
        return {"text": text}

    return {"syntaxTrees": [{"root": {"kind": "CompilationUnit", "members": [{
        "kind": "ModuleDeclaration", "header": {"name": token(name),
            "parameters": {"declarations": [{"kind": "ParameterDeclaration",
                "keyword": token("parameter "), "type": token("int "),
                "declarators": [{"name": token("INIT"), "initializer": token(" = $clog2(8 + 4)")}]}]},
            "ports": {"kind": "AnsiPortList", "ports": [
                {"kind": "ImplicitAnsiPort", "header": {"direction": token("input "),
                    "dataType": token("logic [INIT-1:0]")}, "declarator": {"name": token("d_i")}},
                {"kind": "Comma", "text": ","},
                {"kind": "ImplicitAnsiPort", "header": {"direction": token("output "),
                    "dataType": token("logic [INIT-1:0]")}, "declarator": {"name": token("q_o")}}]}}}]}}]}


def test_symbolic_boundary_uses_authored_syntax():
    """Elaborated AST widths must not replace authored CST expressions."""
    from flexsoc.tasks.design.rtl.graph.boundary import module_boundary

    ports = [{"name": "d_i", "direction": "In", "type": "logic[3:0]"},
             {"name": "q_o", "direction": "Out", "type": "logic[3:0]"}]
    boundary = module_boundary(_cst_header(), "engine", ports)
    assert boundary["parameter_names"] == ["INIT"]
    assert "$clog2(8 + 4)" in boundary["parameters"]
    assert {name: port["declaration"] for name, port in boundary["ports"].items()} == {"d_i": "input logic [INIT-1:0] d_i",
                            "q_o": "output logic [INIT-1:0] q_o"}


def test_reference_rtl_source_conventions():
    """Guard basic source conventions and keep formal checks out of the default TB."""
    import re

    for profile in ("single", "multi"):
        for path in (FIXTURES / profile / "design/rtl/core").rglob("*.sv"):
            source = path.read_bytes().decode("ascii")
            assert source.endswith("\n") and "\r" not in source and "\t" not in source, path
            assert all(len(line) <= 100 and line == line.rstrip()
                       for line in source.splitlines()), path
            declarations = re.findall(r"^(module|package)\s+(\w+)", source, re.M)
            assert len(declarations) == 1 and declarations[0][1] == path.stem, path
            kind, name = declarations[0]
            assert f"end{kind} : {name}" in source, path
    template = (FIXTURES.parent.parent /
                "src/flexsoc/templates/dv/rtl/functional/tb/cocotb/Makefile.j2")
    assert "--assert" not in template.read_text()
    assert "dv/rtl/formal" not in template.read_text()


def test_custom_top_uses_selected_slang_module_and_source(tmp_path):
    """Reject an incorrect selected source and generate the correct parameterized Top with Slang."""
    import json
    import shutil
    import pytest
    from tests.support.cli import CLIClient

    if shutil.which("slang") is None:
        pytest.skip("native Slang unavailable")
    run = tmp_path / "run"
    cli = CLIClient()
    common = ("--ws", run, "--isolated")
    cli.execute("config", "--init", "--name", "widget", "--core-file", "custom/entry.sv",
                "--core-module", "engine", *common).require()
    settings = run / ".flexsoc/settings.json"
    values = json.loads(settings.read_text())
    # The authored domain is intentional, independent of conventional signal names.
    values.update(csr_banks={}, clock_domains=[{
        "name": "transport", "clock": "oscillator", "reset": "clear",
        "reset_polarity": "active_high", "period_ns": 10,
    }])
    settings.write_text(json.dumps(values))
    cli.execute("config", "--validate", *common).require()
    core = run / "design/rtl/core/custom/entry.sv"
    core.parent.mkdir(parents=True)
    other = core.with_name("other.sv")
    rtl = ("module engine #(parameter int INIT = 0) "
           "(input logic oscillator, input logic clear, input logic d_i, output logic q_o);\n"
           "always_ff @(posedge oscillator or posedge clear) "
           "if (clear) q_o <= INIT[0]; else q_o <= d_i;\nendmodule\n")
    core.write_text("// Incorrect selected compilation unit.\n")
    other.write_text(rtl)
    cli.execute("rtl", "--validate", *common).require()
    rejected = cli.execute("rtl", "--top", "--itf", "reg_iface", "--json", *common)
    assert rejected.exit_code != 0 and "selected file" in (rejected.stdout + rejected.stderr)
    assert not (run / "design/rtl/interfaces").exists()
    other.unlink()
    core.write_text(rtl)
    cli.execute("rtl", "--validate", *common).require()
    cli.execute("rtl", "--top", "--itf", "reg_iface", *common).require()
    top = (run / "design/rtl/interfaces/reg_iface/widget.sv").read_text()
    assert "module widget" in top and "engine #(" in top and ".INIT(INIT)" in top
