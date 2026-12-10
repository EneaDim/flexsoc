"""Qualify packed reset-release recognition through actual Slang hierarchy."""
import json
import shutil
import subprocess

import pytest

from flexsoc.tasks.dv.rtl.rdc.checks import run_checks
from flexsoc.tasks.dv.rtl.crossing.structural import load_design


@pytest.mark.eda
@pytest.mark.parametrize("shape", ("clean", "tap", "wrong_release"))
def test_real_reset_shift(tmp_path, shape):
    """Recognize the final lane and expose intermediate taps or invalid release."""
    slang = shutil.which("slang")
    if not slang:
        pytest.skip("Slang executable is unavailable")
    source, ast = tmp_path / "probe.sv", tmp_path / "ast.json"
    tap = "pipe[1]" if shape == "tap" else "1'b0"
    source.write_text(f"""module reset_gen(input logic clk, rst, output logic local_rst, tap);
      logic [3:0] pipe;
      always_ff @(posedge clk or posedge rst)
        if (rst) pipe <= 4'hf; else pipe <= {{1'b{int(shape == 'wrong_release')}, pipe[3:1]}};
      assign local_rst = pipe[0];
      assign tap = {tap};
    endmodule
    module probe(input logic clk, rst, d, output logic q, tap);
      logic local_rst;
      reset_gen u_reset(.clk(clk), .rst(rst), .local_rst(local_rst), .tap(tap));
      always_ff @(posedge clk or posedge local_rst)
        if (local_rst) q <= 0; else q <= d;
    endmodule""")
    process = subprocess.run([slang, "--single-unit", "--top", "probe", "--disable-instance-caching",
                              "--ast-json", str(ast), "--ast-json-source-info", str(source)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    design = load_design(json.loads(ast.read_text()), "probe")
    result = run_checks(design, {"clock_domains": [{"clock": "clk", "reset": "rst"}]})
    checks = {c["id"]: c for c in result["checks"]}
    assert ("probe.u_reset.pipe[0]", "posedge") in result["reset_domains"]
    assert not checks["RDC-001"]["findings"]
    assert not checks["RDC-003"]["findings"]
    assert bool(checks["RDC-008"]["findings"]) is (shape == "tap")
    items = checks["RDC-007"]["findings"]
    assert any(f.get("lanes") == [3, 2, 1, 0] for f in items) is (shape == "clean")
    assert any("lacks" in f["message"] for f in items) is (shape == "wrong_release")
    if shape == "clean":
        assert any(f["status"] == "PASS" and f["obligation"] for f in items)
        assert any(f["status"] == "PASS" for f in checks["RDC-013"]["findings"])
    else:
        assert not any(f["status"] == "PASS" for f in checks["RDC-013"]["findings"])


@pytest.mark.eda
@pytest.mark.parametrize("shape", ("cross_clock", "wrong_polarity", "mixed_polarity", "inverted", "clock_as_reset", "direct", "glitch", "synchronous"))
def test_accellera_reset_failure_modes(tmp_path, shape):
    """Exercise original RTL probes analogous to Annex A figures 44–48, 51 and 52."""
    slang = shutil.which("slang")
    if not slang:
        pytest.skip("Slang executable is unavailable")
    source, ast = tmp_path / "probe.sv", tmp_path / "ast.json"
    cases = {
        "cross_clock": ("always_ff @(posedge ca) gen_rst <= d; always_ff @(posedge cb or posedge gen_rst) if (gen_rst) q <= 0; else q <= d;", "RDC-006", "FAIL"),
        "wrong_polarity": ("always_ff @(posedge ca or posedge rst_n) if (rst_n) q <= 0; else q <= d;", "RDC-002", "FAIL"),
        "mixed_polarity": ("always_ff @(posedge ca or negedge rst_n) if (!rst_n) x <= 0; else x <= d; always_ff @(posedge cb or posedge rst_n) if (rst_n) q <= 0; else q <= x;", "RDC-002", "FAIL"),
        "inverted": ("assign gen_rst = ~rst_n; always_ff @(posedge cb or negedge gen_rst) if (!gen_rst) q <= 0; else q <= d;", "RDC-002", "FAIL"),
        "clock_as_reset": ("always_ff @(posedge cb or posedge ca) if (ca) q <= 0; else q <= d;", "RDC-004", "FAIL"),
        "direct": ("always_ff @(posedge cb or negedge rst_n) if (!rst_n) q <= 0; else q <= d;", "RDC-005", "REVIEW"),
        "glitch": ("assign gen_rst = rst_n & d; always_ff @(posedge cb or negedge gen_rst) if (!gen_rst) q <= 0; else q <= d;", "RDC-012", "REVIEW"),
        "synchronous": ("always_ff @(posedge ca or negedge rst_n) if (!rst_n) x <= 0; else x <= d; always_ff @(posedge cb) if (!rst_n) q <= 0; else q <= x;", "RDC-009", "REVIEW"),
    }
    body, rule, expected = cases[shape]
    source.write_text(f"module probe(input logic ca, cb, rst_n, d, output logic q); logic gen_rst, x; {body} endmodule\n")
    process = subprocess.run([slang, "--single-unit", "--top", "probe", "--disable-instance-caching",
                              "--ast-json", str(ast), "--ast-json-source-info", str(source)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    config = {"clock_domains": [{"clock": "ca", "reset": "rst_n", "reset_polarity": "active_low"},
                                 {"clock": "cb", "reset": "rst_n", "reset_polarity": "active_low"}],
              "clock_relationships": [{"clocks": ["ca", "cb"], "relation": "asynchronous"}]}
    design = load_design(json.loads(ast.read_text()), "probe", config)
    checks = {c["id"]: c for c in run_checks(design, config)["checks"]}
    assert checks[rule]["findings"] and checks[rule]["status"] == expected
    if shape == "synchronous":
        assert checks[rule]["findings"][0]["destination_reset_type"] == "synchronous"
        assert not checks["RDC-010"]["findings"]


@pytest.mark.eda
@pytest.mark.parametrize("combine", (False, True))
def test_real_reset_convergence_per_receiving_lane(tmp_path, combine):
    """Different reset domains on distinct lanes are not a shared logic cone."""
    slang = shutil.which("slang")
    if not slang:
        pytest.skip("Slang executable is unavailable")
    source, ast = tmp_path / "probe.sv", tmp_path / "ast.json"
    data = "{a ^ b, b}" if combine else "{a, b}"
    source.write_text(f"""module probe(input logic clk, ra, rb, d, output logic [1:0] q);
      logic a, b;
      always_ff @(posedge clk or posedge ra) if (ra) a <= 0; else a <= d;
      always_ff @(posedge clk or posedge rb) if (rb) b <= 0; else b <= d;
      always_ff @(posedge clk) q <= {data};
    endmodule""")
    result = subprocess.run([slang, "--single-unit", "--top", "probe", "--disable-instance-caching",
                             "--ast-json", str(ast), "--ast-json-source-info", str(source)],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    design = load_design(json.loads(ast.read_text()), "probe")
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert bool(observed["RDC-011"]["findings"]) is combine
    assert len(observed["RDC-010"]["findings"]) == 2


@pytest.mark.eda
@pytest.mark.parametrize("shape", ("blocking", "wrong_polarity", "unblocked_write", "foreign_control"))
def test_real_reset_isolation_controls(tmp_path, shape):
    """Check actual write guards, control-domain mismatch and sequencing obligations."""
    slang = shutil.which("slang")
    if not slang:
        pytest.skip("Slang executable is unavailable")
    source, ast = tmp_path / "probe.sv", tmp_path / "ast.json"
    guard = {"blocking": "!ra", "wrong_polarity": "ra", "unblocked_write": "!ra", "foreign_control": "ctrl_q"}[shape]
    extra = "if (en) q <= a;" if shape == "unblocked_write" else ""
    source.write_text(f"""module probe(input logic ca, cb, ra, rb, d, en, output logic q);
      logic a, ctrl_q;
      always_ff @(posedge ca or posedge ra) begin
        if (ra) begin a <= 0; ctrl_q <= 0; end
        else begin a <= d; ctrl_q <= en; end
      end
      always_ff @(posedge cb or posedge rb) begin
        if (rb) q <= 0;
        else begin if ({guard}) q <= a; {extra} end
      end
    endmodule""")
    process = subprocess.run([slang, "--single-unit", "--top", "probe", "--disable-instance-caching",
                              "--ast-json", str(ast), "--ast-json-source-info", str(source)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    design = load_design(json.loads(ast.read_text()), "probe")
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    crossing = [f for f in observed["RDC-009"]["findings"] if f["source"]["name"] == "probe.a"]
    assert len(crossing) == 1 and crossing[0]["destination"]["name"] == "probe.q"
    assert observed["RDC-014"]["coverage"] == "OBLIGATION_ONLY" and observed["RDC-014"]["findings"]
    isolation = next(f for f in observed["RDC-015"]["findings"] if f["source"]["name"] == "probe.a")
    assert isolation["status"] == "REVIEW" and isolation["obligation"]
    if shape == "foreign_control":
        assert any(f.get("source", {}).get("name") == "probe.ctrl_q" for f in observed["RDC-016"]["findings"])
    else:
        polarity = next(f for f in observed["RDC-017"]["findings"] if f["source"]["name"] == "probe.a")
        assert polarity["write_guard_levels"] == {"blocking": [[0]], "wrong_polarity": [[1]], "unblocked_write": [[0], []]}[shape]
        assert ("Every observed" in polarity["message"]) is (shape == "blocking")


@pytest.mark.eda
@pytest.mark.parametrize("known", (False, True))
def test_real_internal_synchronous_reset_override(tmp_path, known):
    """Recognize a final reset override only for a known internal reset event."""
    slang = shutil.which("slang")
    if not slang:
        pytest.skip("Slang executable is unavailable")
    source, ast = tmp_path / "probe.sv", tmp_path / "ast.json"
    guard = "local_rst" if known else "en"
    source.write_text(f"""module probe(input logic clk, rst, d, en, output logic q, async_q);
      logic local_rst;
      always_ff @(posedge clk or posedge rst) if (rst) local_rst <= 1; else local_rst <= 0;
      always_ff @(posedge clk or posedge local_rst) if (local_rst) async_q <= 0; else async_q <= d;
      always_ff @(posedge clk) begin
        q <= async_q;
        if ({guard}) q <= 0;
      end
    endmodule""")
    proc = subprocess.run([slang, "--single-unit", "--top", "probe", "--disable-instance-caching",
                           "--ast-json", str(ast), "--ast-json-source-info", str(source)],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    result = run_checks(load_design(json.loads(ast.read_text()), "probe"), {})
    assert result["reset_type_counts"]["synchronous"] == int(known)
    checks = {c["id"]: c for c in result["checks"]}
    rule = "RDC-009" if known else "RDC-010"
    assert any(item["destination"]["name"] == "probe.q" and item["assessment"] == "REVIEW"
               for item in checks[rule]["findings"])


@pytest.mark.eda
@pytest.mark.parametrize("separate_gate", (False, True))
def test_real_generated_assertion_identity(tmp_path, separate_gate):
    """Keep exact common assertion identity without merging independent release chains."""
    slang = shutil.which("slang")
    if not slang:
        pytest.skip("Slang executable is unavailable")
    source, ast = tmp_path / "probe.sv", tmp_path / "ast.json"
    second = "phy_rst & !rst_n" if separate_gate else "common_rst"
    source.write_text(f"""module reset_gen(input logic clk, rst, output logic local_rst);
      logic [1:0] pipe;
      always_ff @(posedge clk or posedge rst)
        if (rst) pipe <= 2'b11; else pipe <= {{1'b0, pipe[1]}};
      assign local_rst = pipe[0];
    endmodule
    module probe(input logic ca, cb, rst_n, phy_rst, d, output logic qa, qb);
      logic common_rst, other_rst, local_a, local_b;
      assign common_rst = phy_rst | !rst_n;
      assign other_rst = {second};
      reset_gen a(.clk(ca), .rst(common_rst), .local_rst(local_a));
      reset_gen b(.clk(cb), .rst(other_rst), .local_rst(local_b));
      always_ff @(posedge ca or posedge local_a) if (local_a) qa <= 0; else qa <= d;
      always_ff @(posedge cb or posedge local_b) if (local_b) qb <= 0; else qb <= qa;
    endmodule""")
    process = subprocess.run([slang, "--single-unit", "--top", "probe", "--disable-instance-caching",
                              "--ast-json", str(ast), "--ast-json-source-info", str(source)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    config = {"clock_domains": [{"clock": "ca", "reset": "rst_n", "reset_polarity": "active_low"},
                                 {"clock": "cb", "reset": "phy_rst", "reset_polarity": "active_high"}]}
    result = run_checks(load_design(json.loads(ast.read_text()), "probe", config), config)
    checks = {c["id"]: c for c in result["checks"]}
    assert not checks["RDC-001"]["findings"]
    assert not checks["RDC-003"]["findings"]
    assert len(result["generated_reset_assertions"]) == (2 if separate_gate else 1)
    assert sum(len(group["release_chains"]) for group in result["generated_reset_assertions"]) == 2
    assert any(f["source"]["name"] == "probe.qa" and f["destination"]["name"] == "probe.qb"
               and f["assessment"] == "REVIEW" for f in checks["RDC-009"]["findings"])
    assert checks["RDC-012"]["findings"] and checks["RDC-012"]["status"] == "REVIEW"
