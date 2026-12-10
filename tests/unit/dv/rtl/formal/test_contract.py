"""FORMAL configuration, source inventory, result semantics and template contracts."""
from tests.support.paths import REPOSITORY as TEST_REPOSITORY
import json
from pathlib import Path

import pytest

from flexsoc.interfaces.cli.main import FlexSoCCLI
from flexsoc.tasks.dv.rtl.formal.config import DEFAULTS, read_config
from flexsoc.tasks.dv.rtl.formal.sby import (inventory, normalized, pin_compliance, backend_diagnostic,
                                           run_job, native_results, write_job, SMT_ENGINE, PDR_ENGINE)
from flexsoc.templates.engine import templates


@pytest.mark.parametrize("mode,native,overall,witness,expected", [
    ("bmc", "PASS", "PASS", False, "UNKNOWN"),
    ("prove", "PASS", "PASS", False, "PROVEN"),
    ("prove", "FAIL", "UNKNOWN", False, "UNKNOWN"),
    ("prove", "FAIL", "FAIL", True, "FAILED"),
    ("prove", "UNKNOWN", "TIMEOUT", False, "TIMEOUT"),
    ("cover", "PASS", "PASS", True, "COVERED"),
    ("cover", "FAIL", "FAIL", False, "UNKNOWN"),
    ("prove", "PASS", "ERROR", False, "NOT_RUN"),
])
def test_outcome_semantics(mode, native, overall, witness, expected):
    """Test pure classification rules, not simulated EDA execution."""
    assert normalized(mode, native, overall, witness) == expected


def test_config_and_macro_contract(tmp_path):
    """Reject invalid budgets and known disabled macro constructs."""
    path = tmp_path / "formal.json"
    path.write_text(json.dumps(DEFAULTS))
    assert read_config(path) == DEFAULTS
    path.write_text(json.dumps(dict(DEFAULTS, depth=0)))
    with pytest.raises(ValueError, match="positive integer"):
        read_config(path)
    assert inventory('`ASSERT(A, x, clk, rst)\n`COVER_FPV(C, x, clk, rst)') == {"A": "ASSERT", "C": "COVER"}
    with pytest.raises(ValueError, match="unsupported|disabled"):
        inventory('`ASSERT_KNOWN(X, data)')
    with pytest.raises(ValueError, match="named native"):
        inventory('`ASSERT(A, x, clk, rst)', native_only=True)


@pytest.mark.parametrize("interface", ["reg_iface", "tlul", "axi_lite"])
def test_generic_csr_templates(interface):
    """Render legal-access obligations from arbitrary register metadata."""
    text = templates.render("dv/rtl/formal/formal.sv.j2", target="csr_bank", block="example",
        interface=interface, register_count=2,
        operations=[dict(index=1, offset=4, write=0, name="Read_TEST")], response_cycles=12,
        modules={"prim_subreg", "prim_subreg_arb", "prim_subreg_ext"})
    labels = inventory(text)
    assert labels["Read_TEST_C"] == "COVER"
    assert labels["LegalSelection_M"] == "ASSUME"
    assert labels["CoreAddress_A"] == "ASSERT" and labels["ReadData_A"] == "ASSERT"
    assert "CoreWriteData_A" not in labels
    assert "example_reg_top dut" in text and '`include "prim_assert.sv"' not in text
    assert "|=>" not in text and "|->" not in text
    assert "bind prim_subreg" not in text
    assert "addr_q <=" not in text and "write_q <=" not in text
    assert "MasterSelection_A" in labels and "CoreDecode_A" not in labels
    assert "`undef" not in text


def test_common_csr_template_from_metadata():
    """Independent field expectations are rendered from metadata, not DUT parameters."""
    from flexsoc.tasks.dv.rtl.formal.config import reset_value
    def field(name, sw, reset, **kwargs):
        return dict(dict(name=name, path=name, lsb=0, msb=3, width=4,
                         reset=reset_value(reset, 4), sw=sw, readable=True, writable=True,
                         hw_read=True, hw_write=False, hwqe=False, hwre=False, external=False, constant=False), **kwargs)
    registers = [dict(index=i, offset=i*4, fields=[f]) for i, f in enumerate([
        field("control", "rw", 3), field("irq", "rw1c", False, hw_write=True),
        field("status", "ro", None, external=True, writable=False, hw_write=True, hw_read=False),
        field("command", "wo", None, external=True, readable=False, hwqe=True),
        field("clear", "rc", True), field("identity", "ro", 5, writable=False, constant=True, hw_read=False)])]
    text = templates.render("dv/rtl/formal/formal.sv.j2", target="csr_core", block="example",
        register_count=len(registers), registers=registers,
        operations=[dict(index=0, offset=0, write=1, name="Write_CTRL")])
    labels = inventory(text, native_only=True)
    assert labels["CoreDecode_A"] == labels["CoreReadMux_A"] == "ASSERT"
    assert labels["control_State_A"] == labels["irq_State_A"] == "ASSERT"
    assert "control_next <= 4'd3" in text and "irq_base & ~irq_wd" in text
    assert "irq_next <= 4'd0" in text and "clear_next <= 4'd1" in text
    assert "'dTrue" not in text and "'dFalse" not in text
    assert "clear_next <= '0" in text and "4'd5" in text
    assert "status_State_A" not in labels and "identity_State_A" not in labels
    assert "command_ExternalWrite_A" in labels and "command_HardwareStrobe_A" in labels
    assert "example_reg_core dut" in text and "example_reg_top dut" not in text
    assert "bind prim_subreg" not in text and ".RESVAL" not in text



def test_csr_hardware_strobe_contract():
    """Check registered write and external read strobes against independent metadata."""
    def field(name, **kwargs):
        """Build a representative register field."""
        return dict(dict(name=name, path=name, lsb=0, msb=3, width=4,
                         reset=0, sw="rw", readable=True, writable=True,
                         hw_read=True, hw_write=False, hwqe=True, hwre=False,
                         external=False, constant=False), **kwargs)

    registers = [dict(index=0, offset=0, fields=[
        field("compare"), field("hardware", hw_write=True, hwqe=False),
        field("readonly", sw="ro", writable=False, hw_write=True, hwqe=False)]),
        dict(index=1, offset=4, fields=[field("rdata", sw="ro", writable=False,
                                             external=True, hw_write=True, hwqe=False, hwre=True)])]
    text = templates.render("dv/rtl/formal/formal.sv.j2", target="csr_core", block="example",
                            register_count=2, registers=registers,
                            operations=[dict(index=0, offset=0, write=1, name="Write_COMPARE"),
                                        dict(index=1, offset=4, write=0, name="Read_RDATA")])
    labels = inventory(text, native_only=True)
    assert labels["compare_HardwareStrobe_A"] == "ASSERT"
    assert labels["rdata_HardwareReadStrobe_A"] == "ASSERT"
    assert "reg_0_qe_expected <= rst_ni" in text
    assert "&& ((fire && decoded_hit[0] && req.write) || hw2reg_i.hardware.de)" in text
    assert "&& ((fire && decoded_hit[0] && req.write) || hw2reg_i.readonly.de)" not in text
    assert "reg2hw.compare.qe == reg_0_qe_expected" in text
    assert "reg2hw.rdata.re ==" in text and "(fire && decoded_hit[1] && !req.write)" in text
    assert "reg_1_qe_expected" not in text
    assert "hardware_HardwareStrobe_A" not in labels
    assert "rdata_State_A" not in labels


@pytest.mark.parametrize("profile,labels", [
    ("rv_timer", {"compare_v0_HardwareStrobe_A"}),
    ("uart", {"wdata_HardwareStrobe_A", "fifo_ctrl_rxrst_HardwareStrobe_A",
              "fifo_ctrl_txrst_HardwareStrobe_A", "rdata_HardwareReadStrobe_A",
              "status_rxempty_HardwareReadStrobe_A"}),
])
def test_peripheral_csr_strobe_metadata(profile, labels):
    """Parse the actual peripheral HJSON and render all required strobe obligations."""
    pytest.importorskip("hjson")
    from flexsoc.tasks.dv.rtl.formal.config import csr_metadata

    repo = TEST_REPOSITORY
    source = repo / "tests/fixtures" / profile / "design/rtl/csr" / f"{profile}.hjson"
    metadata, _ = csr_metadata(repo, source)
    text = templates.render("dv/rtl/formal/formal.sv.j2", target="csr_core", block=profile, **metadata)
    assert labels <= set(inventory(text, native_only=True))

def test_native_property_identity():
    """Do not match anonymous witness names or an unrelated instance name."""
    from flexsoc.tasks.dv.rtl.formal.sby import native_label
    assert native_label(r"top.u_checker.\Ready_C") == "Ready_C"
    assert native_label("top.Ready_C._witness_.check_42") == "check_42"
    assert inventory("// ignored: assert (1);\nReady_C: cover (x);", locations=True) == {"Ready_C": 2}
    assert inventory("A: assert (1);\nA: assert (1);", locations=True) == {}


def test_formal_compilation_units():
    """Use a single explicit macro policy and keep the authored harness separate."""
    header = (TEST_REPOSITORY / "hw/ips/pkgs/prim_assert.sv").read_text()
    assert "FLEXSOC_FORMAL" not in header and "`elsif __slang__" in header
    domain = dict(clock="clk_i", reset="rst_ni", reset_polarity="active_low")
    checker = Path("/workspace with spaces/vip/check.sv")
    ip = templates.render("dv/rtl/formal/formal.sv.j2", target="ip", top="example",
                          reset_environment=[[domain]], default_environment=True, formal_sources=[checker])
    assert "`undef" not in ip and '`include "prim_assert.sv"' not in ip
    assert f'`include "{checker}"' in ip
    assert "bind example flexsoc_reset_0" in ip
    assert inventory(ip)["ResetReleased_0_C"] == "COVER"
    assert inventory(ip)["ResetSequence_0_0_M"] == "ASSUME"
    assert "initial" not in ip
    other = dict(clock="other_clk", reset="other_reset", reset_polarity="active_high")
    grouped = templates.render("dv/rtl/formal/formal.sv.j2", target="ip", top="example",
                               reset_environment=[[domain, other]], default_environment=True, formal_sources=[])
    assert "wire released = started_0 && started_1;" in grouped
    assert "released != !reset_0" in grouped and "released != reset_1" in grouped
    assert inventory(grouped)["ResetSequence_0_1_M"] == "ASSUME"
    custom = templates.render("dv/rtl/formal/formal.sv.j2", target="ip", top="example",
                              reset_environment=[[domain]], default_environment=False, formal_sources=[checker])
    assert "flexsoc_reset_0" not in custom and "`undef" not in custom
    bank = dict(label="main", block="example", clock="clk_i", reset="rst_ni", prefix="",
                req="reg_req_i", rsp="reg_rsp_o", req_type="example_reg_pkg::reg_req_t",
                rsp_type="example_reg_pkg::reg_rsp_t", reg2hw="reg2hw_o", hw2reg="hw2reg_i")
    top = templates.render("dv/rtl/formal/formal.sv.j2", target="csr_top", top="example",
                           reset_environment=[[domain]], default_environment=True, banks=[bank])
    assert "`undef" not in top and '`include "prim_assert.sv"' not in top
    assert inventory(top)["main_RequestLink_A"] == "ASSERT"
    assert inventory(top)["main_TopAccess_C"] == "COVER"


def test_help_and_conflicts(tmp_path, capsys):
    """Help and invalid options must not create formal inputs."""
    cli = FlexSoCCLI()
    assert cli(["formal", "-h"]) == 0
    help_text = capsys.readouterr().out
    for text in ("--scope", "CSR register core", "CSR transport", "CSR top", "Optional", "ABC PDR"):
        assert text in help_text
    assert cli(["formal", "--setup", "--run", "--ws", str(tmp_path)]) != 0
    assert not (tmp_path / "dv").exists()


@pytest.mark.parametrize("version,expected", [("Yosys 0.69", "PINNED"), ("Yosys 0.67", "MISMATCH"),
                                                ("Yosys 0.690", "MISMATCH"), ("", "UNKNOWN")])
def test_pin_policy(version, expected):
    """Classify version strings independently of the actual proof engine."""
    pins = {"YOSYS_VERSION": "0.69", "SBY_VERSION": "0.69", "BITWUZLA_VERSION": "0.9.1"}
    tools = {"yosys": {"version": version, "version_returncode": 0},
             "sby": {"version": "SBY v0.69", "version_returncode": 0},
             "bitwuzla": {"version": "0.9.1", "version_returncode": 0}}
    assert pin_compliance(tools, pins) == expected


def test_missing_native_status_is_not_a_proof(tmp_path):
    """A PASS token without the native property inventory cannot qualify."""
    with pytest.raises(ValueError, match="database missing"):
        native_results(tmp_path, "prove", "PASS", {"Expected_A": "ASSERT"})


@pytest.mark.parametrize("text,expected", [
    ("checker.sv:42: error: unsupported SVA feature", "UNSUPPORTED_SVA"),
    ("checker.sv:42: error: concurrent assertion is not supported", "UNSUPPORTED_SVA"),
    ("yosys version is not pinned", "BACKEND_ERROR"),
    ("ERROR: unsupported module parameter", "BACKEND_ERROR"),
    ("error: SVA name is undeclared", "BACKEND_ERROR"),
    ("warning: unsupported SVA feature\nerror: missing module", "BACKEND_ERROR"),
])
def test_specific_backend_diagnostic(text, expected):
    """Do not classify unrelated frontend or tool failures as SVA limitations."""
    assert backend_diagnostic(text) == expected


def test_missing_tools_are_recorded_without_engine(tmp_path, monkeypatch):
    """Use a genuinely empty PATH; diagnostic mode cannot bypass missing tools."""
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    lock = TEST_REPOSITORY / "src/flexsoc/tasks/core/toolchain/toolchain.lock"
    for allow in (False, True):
        folder = tmp_path / str(allow)
        result = run_job(folder, "example", (), (), {"Expected_A": "ASSERT"},
                         "prove", 8, 10, False, lock, allow)
        assert result["diagnostic_code"] == "TOOL_MISSING" and not result["engine_started"]
        assert result["native_status"] == "ERROR" and result["properties"][0]["status"] == "NOT_RUN"
        assert (folder / "preflight.log").is_file() and (folder / "diagnostic.txt").is_file()
        assert not (folder / "job.sby").exists()


def test_gate_and_policy_cli(tmp_path, capsys, monkeypatch):
    """Read-only acceptance rejects an unexecuted target and invalid combinations."""
    from flexsoc.executors.process import snapshot_files
    cli, run = FlexSoCCLI(), tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "example"]) == 0
    assert cli(["formal", "--setup"]) == 0
    assert cli(["formal", "--validate"]) == 0
    capsys.readouterr()
    before = snapshot_files(run)
    assert cli(["formal", "--scope", "ip", "--itf", "reg_iface", "--require-eligible", "--json"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["acceptance"] == "NOT_ELIGIBLE" and result["qualification"] == "NOT_EVALUATED"
    assert result["targets"][0]["target"] == "ip" and "PROVE_OR_COVER_MISSING" in result["targets"][0]["issues"]
    assert cli(["formal", "--summary", "--scope", "ip", "--itf", "reg_iface", "--plain"]) == 0
    assert "FORMAL ACCEPTANCE" in capsys.readouterr().out
    assert cli(["formal", "--summary", "--allow-unpinned"]) != 0
    assert cli(["formal", "--require-eligible", "--mode", "bmc"]) != 0
    assert snapshot_files(run) == before


@pytest.mark.parametrize("policy,compliance,evidence,expected", [
    ("PINNED_ONLY", "PINNED", "CLEAN", "ELIGIBLE"),
    ("DIAGNOSTIC", "PINNED", "CLEAN", "NOT_ELIGIBLE"),
    ("DIAGNOSTIC", "MISMATCH", "CLEAN", "NOT_ELIGIBLE"),
    ("PINNED_ONLY", "PINNED", "STALE", "NOT_ELIGIBLE"),
])
def test_acceptance_record_contract(policy, compliance, evidence, expected, tmp_path):
    """Exercise the pure acceptance reducer on illustrative record metadata, not proofs."""
    from flexsoc.tasks.dv.rtl.formal.formal import FormalVerification
    base = dict(interface="reg_iface", target="ip", complete=True, evidence=evidence,
                execution_policy=policy, toolchain_status=compliance, frontend="BUILTIN",
                dependencies={"example.sv": "example-hash"}, harness_sha256="harness-hash",
                engine=SMT_ENGINE, top="top", multiclock=False, proof_scope="ip_top",
                tools={name: {"sha256": "example-hash"} for name in
                       ("yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout")})
    prove = dict(base, mode="prove", properties=[dict(id="Ready_A", hierarchy="top.Ready_A", status="PROVEN")])
    cover = dict(base, mode="cover", properties=[dict(id="Ready_C", hierarchy="top.Ready_C", status="COVERED", trace="example.vcd")])
    def acceptance(records, planned=(("reg_iface", "ip"),)):
        """Evaluate only the explicitly supplied test record contract."""
        return FormalVerification.build_result("summary", tmp_path, "CLEAN", records, "RECORDED", planned).as_dict()["acceptance"]
    assert acceptance((prove, cover)) == expected
    assert acceptance((prove,)) == "NOT_ELIGIBLE"
    assert acceptance((dict(prove, tools={}), dict(cover, tools={}))) == "NOT_ELIGIBLE"
    assert acceptance((prove, dict(cover, properties=[dict(id="Ready_C", hierarchy="top.Ready_C", status="COVERED")]))) == "NOT_ELIGIBLE"
    assert acceptance((prove, cover), (("reg_iface", "ip"), ("tlul", "ip"))) == "NOT_ELIGIBLE"
    assert acceptance((prove, dict(cover, dependencies={}))) == "NOT_ELIGIBLE"
    assert acceptance((prove, dict(cover, properties=[dict(id="Ready_C2", hierarchy="top.Ready_C2", status="COVERED")]))) == "NOT_ELIGIBLE"


def test_multiple_unelaborated_properties_and_native_diagnostic(tmp_path):
    """All missing obligations remain visible, including after the first missing row."""
    from flexsoc.tasks.dv.rtl.formal.sby import native_results, native_error_excerpt
    rows = native_results(tmp_path, "prove", "ERROR", {"First_A": "ASSERT", "Second_A": "ASSERT"})
    assert [row["id"] for row in rows] == ["First_A", "Second_A"]
    assert all(row["status"] == "NOT_RUN" for row in rows)
    model = tmp_path / "engine/model/design.log"
    model.parent.mkdir(parents=True)
    model.write_text("reading RTL\nERROR: native frontend failure\n")
    assert "ERROR: native frontend failure" in native_error_excerpt(tmp_path, "SBY failed")


@pytest.mark.parametrize("mode,multiclock", [("prove", False), ("bmc", False), ("cover", True)])
@pytest.mark.parametrize("frontend", ["BUILTIN", "PLUGIN"])
def test_sby_script_uses_slang_command_file(tmp_path, frontend, mode, multiclock):
    """Keep quoted source names out of Yosys script arguments, including spaces."""
    folder = tmp_path / "attempt with spaces"
    folder.mkdir()
    sources = (tmp_path / "rtl/core.sv", folder / "formal.sv")
    includes = (tmp_path / "include with spaces", tmp_path / "packages")
    job = write_job(folder, "example", sources, includes, mode, 32, 120, multiclock, frontend)
    text = job.read_text()
    assert text.startswith(f"[options]\nmode {mode}\ndepth 32\ntimeout 120\nmulticlock {'on' if multiclock else 'off'}\n")
    assert "[engines]\nsmtbmc bitwuzla\n" in text
    script = text.split("[script]\n", 1)[1].splitlines()
    expected = ["read_slang --top example -F ../../sources.f", "hierarchy -check -top example",
                "proc", "check -assert"]
    assert script == (["plugin -i slang"] if frontend == "PLUGIN" else []) + expected
    cwd = folder / "engine/src"
    cwd.mkdir(parents=True)
    assert (cwd / "../../sources.f").resolve() == (folder / "sources.f").resolve()
    assert (folder / "sources.f").read_text().splitlines() == [
        *(f'-I "{path}"' for path in includes), *(f'"{path}"' for path in sources)]


@pytest.mark.parametrize("name", ["relative.sv", "/rtl/a#b.sv", "/rtl/$VAR.sv",
                                 "/rtl/a\nb.sv", '/rtl/a"b.sv', "/rtl/*.sv", "/rtl/a,b.sv",
                                 "/rtl/.../b.sv"])
def test_sby_script_rejects_ambiguous_source_paths(tmp_path, name):
    """Do not interpret authored paths as file patterns, comments or environment variables."""
    with pytest.raises(ValueError, match="unsupported formal source path"):
        write_job(tmp_path, "example", (Path(name),), (), "prove", 8, 10, False, "BUILTIN")
    assert not (tmp_path / "job.sby").exists()
    assert not (tmp_path / "sources.f").exists()


@pytest.mark.parametrize("value,width,expected", [
    (False, 1, 0), (True, 1, 1), (65536, 18, 65536), (0, 32, 0),
    (0xffffffff, 32, 0xffffffff), (None, 8, None),
])
def test_csr_reset_metadata_normalizes_reggen_values(value, width, expected):
    """RegGen parses 0/1 as bool as well as integers; Jinja must see a bit value."""
    from flexsoc.tasks.dv.rtl.formal.config import reset_value
    result = reset_value(value, width)
    assert result == expected
    assert result is None or type(result) is int


@pytest.mark.parametrize("value,width", [("1", 1), (-1, 4), (16, 4), (1.0, 1), (1, 0)])
def test_csr_reset_metadata_rejects_invalid_values(value, width):
    from flexsoc.tasks.dv.rtl.formal.config import reset_value
    with pytest.raises(ValueError, match="does not fit"):
        reset_value(value, width)


def test_native_source_identity_and_distinct_declarations(tmp_path):
    """Exact source position recovers a lowered name, never a nearby or unrelated one."""
    from flexsoc.tasks.dv.rtl.formal.sby import source_declaration, missing_declarations
    first, second = tmp_path / "formal.sv", tmp_path / "other.sv"
    engine = tmp_path / "engine"
    (engine / "src").mkdir(parents=True)
    text = "// contract\n  Ready_C: cover (ready);\n  Ready_A: assert (ready);\n"
    sources = {first: text, second: text}
    span = "../../formal.sv:2.3-2.25"
    assert source_declaration(engine, span, "COVER", sources) == ("Ready_C", f"{first}:2")
    assert source_declaration(engine, span, "ASSERT", sources) is None
    assert source_declaration(engine, "../../formal.sv:2.4-2.25", "COVER", sources) is None
    assert source_declaration(engine, "../../unlisted.sv:2.3-2.25", "COVER", sources) is None
    assert source_declaration(engine, "../../formal.sv:2.3-2.8", "COVER", sources) is None
    assert source_declaration(engine, "../../formal.sv:99.3-99.25", "COVER", sources) is None
    expected = {"Ready_C": "COVER"}
    # Two instances of the first declaration do not establish the second one.
    observations = [{"authored_label": "Ready_C", "declared_source": f"{first}:2", "hierarchy": f"top.u{i}.Ready_C"}
                    for i in range(2)]
    assert missing_declarations(observations, expected, "COVER", sources) == [
        {"id": "Ready_C", "declared_source": f"{second}:2"}]
    observations.append({"authored_label": "Ready_C", "declared_source": f"{second}:2"})
    assert missing_declarations(observations, expected, "COVER", sources) == []
    # A name without source attribution cannot satisfy a known declaration.
    assert len(missing_declarations([{"authored_label": "Ready_C"}], expected, "COVER", sources)) == 2


@pytest.mark.parametrize("interface,scope,mode,engine", [
    ("axi_lite", "bank_transport", "prove", PDR_ENGINE),
    ("axi_lite", "bank_transport", "cover", SMT_ENGINE),
    ("axi_lite", "bank_transport", "bmc", SMT_ENGINE),
    ("axi_lite", "register_core", "prove", SMT_ENGINE),
    ("axi_lite", "top_connection", "prove", SMT_ENGINE),
    ("axi_lite", "ip_top", "prove", SMT_ENGINE),
    ("tlul", "bank_transport", "prove", SMT_ENGINE),
    ("reg_iface", "bank_transport", "prove", SMT_ENGINE),
])
def test_proof_strategy(interface, scope, mode, engine, tmp_path):
    """Select strategies by verification objective, not DUT vendor or fixture name."""
    from flexsoc.tasks.dv.rtl.formal.formal import proof_engine
    assert proof_engine(interface, scope, mode) == engine
    job = write_job(tmp_path, "top", (), (), mode, 32, 120, False, "BUILTIN", engine)
    assert f"[engines]\n{engine}\n" in job.read_text()
    assert "setundef" not in job.read_text()
    assert ("aigsmt bitwuzla\n" in job.read_text()) == (engine == PDR_ENGINE)


@pytest.mark.parametrize("mode,multiclock", [("cover", False), ("bmc", False), ("prove", True)])
def test_pdr_rejects_unsupported_job(tmp_path, mode, multiclock):
    """Do not silently rewrite the model or use PDR as a bounded/cover engine."""
    with pytest.raises(ValueError, match="engine/mode/clock"):
        write_job(tmp_path, "top", (), (), mode, 32, 120, multiclock, "BUILTIN", PDR_ENGINE)
    lock = TEST_REPOSITORY / "src/flexsoc/tasks/core/toolchain/toolchain.lock"
    result = run_job(tmp_path, "top", (), (), {"Check_A": "ASSERT"}, mode, 32, 120,
                     multiclock, lock, engine=PDR_ENGINE)
    assert result["diagnostic_code"] == "UNSUPPORTED_STRATEGY" and not result["engine_started"]


def test_cross_engine_acceptance(tmp_path):
    """Only a complete PDR/SMT pair over the identical model and shared tools can qualify."""
    from flexsoc.tasks.dv.rtl.formal.formal import FormalVerification
    from flexsoc.tasks.dv.rtl.formal.sby import COMMON_TOOLS, PDR_TOOLS
    tools = {name: {"sha256": name} for name in COMMON_TOOLS}
    common = dict(interface="axi_lite", target="csr_main", complete=True, evidence="CLEAN",
                  execution_policy="PINNED_ONLY", toolchain_status="PINNED", frontend="BUILTIN",
                  dependencies={"rtl.sv": "sha"}, harness_sha256="harness", top="top", multiclock=False,
                  proof_scope="bank_transport")
    abc = {"sha256": "abc", "version": "UC Berkeley, ABC test metadata", "version_returncode": 0}
    witness = {"sha256": "witness", "version": "Usage: yosys-witness", "version_returncode": 0}
    pdr_tools = {**tools, "yosys-abc": abc, "yosys-witness": witness}
    assert set(pdr_tools) == COMMON_TOOLS | PDR_TOOLS
    prove = dict(common, mode="prove", engine=PDR_ENGINE, tools=pdr_tools,
                 properties=[dict(id="Ready_A", status="PROVEN", hierarchy="top.Ready_A")])
    cover = dict(common, mode="cover", engine=SMT_ENGINE, tools=tools,
                 properties=[dict(id="Ready_C", status="COVERED", hierarchy="top.Ready_C", trace="trace.vcd")])
    def acceptance(p, c):
        """Run the actual pure acceptance reducer on illustrative metadata."""
        return FormalVerification.build_result("summary", tmp_path, "CLEAN", (p, c), "RECORDED",
                                       (("axi_lite", "csr_main"),))
    result = acceptance(prove, cover)
    assert result.acceptance == "ELIGIBLE"
    assert result.records[0]["properties"][0]["vacuity_status"] == "NON_VACUOUS"
    for changed in (dict(cover, harness_sha256="different"), dict(cover, top="other"),
                    dict(cover, proof_scope="register_core"),
                    dict(cover, dependencies={}), dict(cover, tools={**tools, "yosys": {"sha256": "other"}})):
        assert acceptance(prove, changed).acceptance == "NOT_ELIGIBLE"
    for changed in (dict(prove, tools=tools), dict(prove, engine=SMT_ENGINE),
                    dict(prove, tools={**tools, "yosys-abc": abc}),
                    dict(prove, tools={**pdr_tools, "yosys-abc": {"version_returncode": 1}}),
                    dict(prove, tools={**pdr_tools, "yosys-witness": {"version_returncode": 1}}),
                    dict(prove, evidence="STALE"), dict(prove, execution_policy="DIAGNOSTIC")):
        assert acceptance(changed, cover).acceptance == "NOT_ELIGIBLE"


def test_authored_ip_plan(tmp_path, capsys, monkeypatch):
    """Validate complete source allocation, named selection and read-only missing-target gates."""
    from flexsoc.executors.process import snapshot_files
    cli, run = FlexSoCCLI(), tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "example"]) == 0
    assert cli(["formal", "--setup"]) == 0
    folder = run / "dv/rtl/formal"
    for name in ("a", "b"):
        (folder / f"vip/{name}.sv").write_text(f"module {name}; always_comb {name}_A: assert (1); endmodule\n")
    config = folder / "formal.json"
    groups = {"ip_a": {"sources": ["vip/a.sv"], "cover_depth": 192},
              "ip_b": {"sources": ["vip/b.sv"]}}
    config.write_text(json.dumps(dict(DEFAULTS, ip_targets=groups)))
    assert cli(["formal", "--validate"]) == 0
    capsys.readouterr()
    before = snapshot_files(run)
    assert cli(["formal", "--scope", "ip", "--itf", "reg_iface", "--require-eligible", "--json"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert {t["target"] for t in result["targets"]} == {"ip_a", "ip_b"}
    assert cli(["formal", "--itf", "reg_iface", "--json"]) == 0
    default = json.loads(capsys.readouterr().out)
    assert not default["targets"] and default["acceptance"] == "NOT_ELIGIBLE"
    assert cli(["formal", "--scope", "ip", "--itf", "reg_iface", "--target", "ip_a", "--json"]) == 0
    assert [t["target"] for t in json.loads(capsys.readouterr().out)["targets"]] == ["ip_a"]
    assert snapshot_files(run) == before
    for invalid in ({"ip_a": groups["ip_a"]}, {**groups, "csr_main": groups["ip_a"]},
                    {**groups, "ip_a": {"sources": ["../outside.sv"]}},
                    {**groups, "ip_a": dict(groups["ip_a"], cover_depth=0)}):
        config.write_text(json.dumps(dict(DEFAULTS, ip_targets=invalid)))
        with pytest.raises(ValueError):
            read_config(config)
    old = {key: value for key, value in DEFAULTS.items() if key != "ip_targets"}
    config.write_text(json.dumps(old))
    assert read_config(config)["ip_targets"] == {}
    assert json.loads(config.read_text()) == old


def test_multi_fixture_plan_preserves_all_checker_sources():
    """Every existing Multi checker and bind remains a mandatory named target input."""
    folder = TEST_REPOSITORY / "tests" / "fixtures/multi/dv/rtl/formal"
    config = read_config(folder / "formal.json")
    assert set(config["ip_targets"]) == {"ip_frontend", "ip_gearbox", "ip_unpacker", "ip_timing"}
    assert all(len(group["sources"]) == 2 for group in config["ip_targets"].values())
    assert {path for group in config["ip_targets"].values() for path in group["sources"]} == {
        path.relative_to(folder).as_posix() for path in folder.rglob("*.sv")}
    assert config["ip_top"] is None


@pytest.mark.parametrize("profile", ["single", "multi", "ethernet"])
def test_formal_fixture_setup_seed_validate(profile, tmp_path, monkeypatch):
    """Preserve default setup budgets unless the fixture authors a replacement."""
    import hashlib
    from scripts.run_ip_flow import seed_fixture
    cli, run = FlexSoCCLI(), tmp_path / "run"
    monkeypatch.setenv("FLEXSOC_WS", str(run))
    assert cli(["config", "--init", "--ws", str(run), "--name", "demo"]) == 0
    assert cli(["formal", "--setup"]) == 0
    folder = run / "dv/rtl/formal"
    config = folder / "formal.json"
    before = {config: hashlib.sha256(config.read_bytes()).hexdigest()}
    seed_fixture(run, profile, "dv/rtl/formal", scaffold_hashes=before)
    assert config.is_file()
    if profile != "multi":
        assert not (TEST_REPOSITORY / "tests" / "fixtures" / profile / "dv/rtl/formal/formal.json").exists()
        assert hashlib.sha256(config.read_bytes()).hexdigest() == before[config]
    assert cli(["formal", "--validate"]) == 0
    assert bool(read_config(config)["ip_targets"]) == (profile == "multi")


def test_soc_formal_selects_authored_interface(tmp_path):
    """AXI Full selects authored system targets, never IP CSR proof plans."""
    from flexsoc.tasks.config.config import ConfigRequest, ConfigTask
    from flexsoc.tasks.dv.rtl.formal.formal import FormalRequest, FormalTask
    run = tmp_path / "run"
    ConfigTask(ConfigRequest("init", run, {"name": "demo", "kind": "soc"})).run()
    top = run / "design/rtl/interfaces/axi/demo.sv"
    top.parent.mkdir(parents=True)
    top.write_text("module demo; endmodule\n")
    task = FormalTask(FormalRequest(tmp_path, run, "setup", "all", "ip"))
    task.run()
    assert task.verification.interfaces() == ("axi",)
    assert task.verification.planned_targets() == (("axi", "ip"),)
    assert task.verification.csr_banks() == {}
    with pytest.raises(ValueError, match="authored formal targets"):
        FormalTask(FormalRequest(tmp_path, run, "run", "axi", "csr"))
