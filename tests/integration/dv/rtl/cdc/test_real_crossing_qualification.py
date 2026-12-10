"""Qualify observed CDC topology using small RTL probes and real Slang output."""
import json
import shutil
import subprocess

import pytest

from flexsoc.tasks.dv.rtl.cdc.checks import run_checks
from flexsoc.tasks.dv.rtl.crossing.structural import load_design


def elaborate(tmp_path, rtl):
    """Run the actual Slang executable and read its elaborated AST."""
    slang = shutil.which("slang")
    if not slang:
        pytest.skip("Slang executable is unavailable")
    source, ast = tmp_path / "probe.sv", tmp_path / "ast.json"
    source.write_text(rtl)
    process = subprocess.run([slang, "--single-unit", "--top", "probe",
                              "--disable-instance-caching", "--ast-json", str(ast),
                              "--ast-json-source-info", str(source)],
                             capture_output=True, text=True, timeout=60)
    assert process.returncode == 0, process.stdout + process.stderr
    return load_design(json.loads(ast.read_text()), "probe")


@pytest.mark.eda
@pytest.mark.parametrize("shape", ("direct", "three_stage", "one_stage", "logic", "tap", "reset_mismatch"))
def test_real_synchronizer_topology(tmp_path, shape):
    """Distinguish direct chains, missing stages, logic, taps and differing resets."""
    reset = "rb" if shape == "reset_mismatch" else "rst_local"
    stage2 = "~meta" if shape == "logic" else "meta"
    extra = "always_ff @(posedge cb or posedge rst_local) if (rst_local) third <= 0; else third <= sync;" if shape == "three_stage" else ""
    second = f"always_ff @(posedge cb or posedge {reset}) if ({reset}) sync <= 0; else sync <= {stage2};" if shape != "one_stage" else ""
    output = "meta" if shape in {"tap", "one_stage"} else "third" if shape == "three_stage" else "sync"
    design = elaborate(tmp_path, f"""module probe(input logic ca, cb, ra, rb, d, output logic y);
      logic q, meta, sync, third, rst_local;
      logic [3:0] reset_pipe;
      always_ff @(posedge cb or posedge ra)
        if (ra) reset_pipe <= '1; else reset_pipe <= {{1'b0, reset_pipe[3:1]}};
      assign rst_local = reset_pipe[0];
      always_ff @(posedge ca or posedge ra) if (ra) q <= 0; else q <= d;
      always_ff @(posedge cb or posedge rst_local) if (rst_local) meta <= 0; else meta <= q;
      {second}
      {extra}
      assign y = {output};
    endmodule""")
    checks = {c["id"]: c for c in run_checks(design, {})["checks"]}
    crossing = next(f for f in checks["CDC-004"]["findings"]
                    if f["source"]["name"] == "probe.q" and f["destination"]["name"] == "probe.meta")
    trace = crossing["rtl_trace"]
    assert crossing["crossing_id"].startswith("CDC-X")
    assert trace["kind"] == "OBSERVED_DEPENDENCY_WITNESS"
    assert trace["path"][0] == "probe.q" and trace["path"][-1] == "probe.meta"
    source_lines = (tmp_path / "probe.sv").read_text().splitlines()
    assignments = [ref for ref in trace["locations"] if ref["role"] == "register_assignment"
                   and ref["signal"] == "probe.meta"]
    assert any("meta <= q" in source_lines[ref["line"] - 1] for ref in assignments)
    assert crossing["source_domain"] == ["ca", "posedge"]
    assert crossing["destination_domain"] == ["cb", "posedge"]
    assert crossing["protection"] == ({"direct": "DIRECT_CHAIN", "three_stage": "DIRECT_CHAIN",
                                       "reset_mismatch": "RESET_MISMATCH"}.get(shape, "NOT_ESTABLISHED"))
    for rule, expected in (("CDC-005", shape in {"one_stage", "logic"}),
                           ("CDC-006", shape == "tap"), ("CDC-007", shape == "logic")):
        assert bool(checks[rule]["findings"]) is expected, checks[rule]


@pytest.mark.eda
@pytest.mark.parametrize("width", (1, 8))
def test_real_mailbox_and_guarded_gray_function(tmp_path, width):
    """Recognize guarded bundled data and a source-registered Gray function."""
    design = elaborate(tmp_path, f"""module probe(input logic ca, cb, rst, en,
      input logic [{width-1}:0] d, output logic [{width-1}:0] y, output logic [3:0] count);
      logic req, req1, req2, ack, ack1, ack2;
      logic [{width-1}:0] payload, captured;
      logic [3:0] bin, gray, meta, sync;
      function automatic logic [3:0] encode(input logic [3:0] current);
        logic [3:0] next_value;
        next_value = current + 4'd1;
        return next_value ^ (next_value >> 1);
      endfunction
      always_ff @(posedge ca or posedge rst) begin
        if (rst) begin req <= 0; payload <= '0; ack1 <= 0; ack2 <= 0; bin <= '0; gray <= '0; end
        else begin
          ack1 <= ack; ack2 <= ack1;
          if (req == ack2) begin req <= ~req; payload <= d; end
          if (en) begin bin <= bin + 4'd1; gray <= encode(bin); end
        end
      end
      always_ff @(posedge cb or posedge rst) begin
        if (rst) begin req1 <= 0; req2 <= 0; ack <= 0; captured <= '0; meta <= '0; sync <= '0; end
        else begin
          req1 <= req; req2 <= req1;
          if (req2 != ack) begin captured <= payload; ack <= req2; end
          meta <= gray; sync <= meta;
        end
      end
      assign y = captured;
      assign count = sync;
    endmodule""")
    checks = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert any(f["source"]["name"] == "probe.payload" and f["destination"]["name"] == "probe.captured"
               for f in checks["CDC-014"]["findings"])
    assert any(f["source"]["name"] == "probe.gray" and f["destination"]["name"] == "probe.meta"
               for f in checks["CDC-015"]["findings"])
    assert not any(f["source"]["name"] == "probe.gray" for f in checks["CDC-010"]["findings"])
    gray, = [f for f in checks["CDC-004"]["findings"] if f["source"]["name"] == "probe.gray"]
    assert gray["assessment"] == "PASS" and gray["obligation_status"] == "OPEN"
    for rule in ("CDC-008", "CDC-009"):
        assert any(f.get("source", {}).get("name") == "probe.gray" and f["status"] == "PASS"
                   for f in checks[rule]["findings"])


@pytest.mark.eda
@pytest.mark.parametrize("shape", ("one_stage", "two_stage", "bus_two_stage", "clock_logic"))
def test_accellera_structural_failure_modes(tmp_path, shape):
    """Exercise original RTL probes analogous to Annex A figures 49, 50 and 52."""
    width = 8 if shape == "bus_two_stage" else 1
    clock = "gated" if shape == "clock_logic" else "cb"
    stage2 = f"always_ff @(posedge {clock}) q2 <= q1;" if shape != "one_stage" else ""
    design = elaborate(tmp_path, f"""module probe(input logic ca, cb, en,
      input logic [{width-1}:0] d, output logic [{width-1}:0] y);
      logic [{width-1}:0] q, q1, q2;
      logic gated;
      assign gated = cb & en;
      always_ff @(posedge ca) q <= d;
      always_ff @(posedge {clock}) q1 <= q;
      {stage2}
      assign y = {'q1' if shape == 'one_stage' else 'q2'};
    endmodule""")
    config = {"clock_domains": [{"clock": "ca"}, {"clock": "cb"}],
              "clock_relationships": [{"clocks": ["ca", "cb"], "relation": "asynchronous"}]}
    checks = {c["id"]: c for c in run_checks(design, config)["checks"]}
    if shape == "one_stage":
        assert checks["CDC-005"]["status"] == "FAIL"
    elif shape == "two_stage":
        assert checks["CDC-004"]["findings"][0]["protection"] == "DIRECT_CHAIN"
        assert not checks["CDC-005"]["findings"]
    elif shape == "bus_two_stage":
        assert checks["CDC-009"]["findings"] and checks["CDC-010"]["findings"]
        assert checks["CDC-004"]["findings"][0]["protection"] == "NOT_ESTABLISHED"
    else:
        assert checks["CDC-013"]["findings"]


@pytest.mark.eda
def test_real_struct_fields_and_array_elements(tmp_path):
    """Resolve nested packed fields and fixed unpacked array elements on real AST output."""
    design = elaborate(tmp_path, """module probe(input logic ca, cb, a, b,
      output logic same_q, cross_q, array_same, array_cross);
      typedef struct packed {logic x; logic y;} inner_t;
      typedef struct packed {logic spare; inner_t payload;} outer_t;
      outer_t record;
      logic qa, qb;
      logic [1:0] arr [0:1];
      always_ff @(posedge ca) qa <= a;
      always_ff @(posedge cb) qb <= b;
      assign record.spare = 1'b0;
      assign record.payload.x = qa;
      assign record.payload.y = qb;
      assign arr[0] = {qa, qa};
      assign arr[1] = {qb, qb};
      always_ff @(posedge ca) begin
        same_q <= record.payload.x;
        cross_q <= record.payload.y;
        array_same <= arr[0][0];
        array_cross <= arr[1][0];
      end
    endmodule""")
    endpoints = {reg.name: key for key, reg in design.registers.items()}
    for dest, source in (("same_q", "qa"), ("cross_q", "qb"), ("array_same", "qa"), ("array_cross", "qb")):
        assert set(design.launch_bits(endpoints[f"probe.{dest}"])) == {endpoints[f"probe.{source}"]}


@pytest.mark.eda
def test_real_toggle_pulse_and_function_read(tmp_path):
    """Identify a pulse decoder and a function's external launch dependency."""
    design = elaborate(tmp_path, """module probe(input logic ca, cb, en,
      output logic pulse, captured);
      logic toggle, meta, sync, delayed;
      function automatic logic sample(); return toggle; endfunction
      always_ff @(posedge ca) if (en) toggle <= ~toggle;
      always_ff @(posedge cb) begin
        meta <= toggle;
        sync <= meta;
        delayed <= sync;
        captured <= sample();
      end
      assign pulse = sync ^ delayed;
    endmodule""")
    checks = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert any(f.get("protocol") == "TOGGLE_PULSE" for f in checks["CDC-014"]["findings"])
    assert any(f["source"]["name"] == "probe.toggle" and f["destination"]["name"] == "probe.captured"
               for f in checks["CDC-004"]["findings"])


@pytest.mark.eda
@pytest.mark.parametrize("unguarded", (False, True))
def test_real_capture_control_is_per_write(tmp_path, unguarded):
    """Qualify a mailbox and reject an extra unguarded payload update."""
    extra = "if (extra) captured <= payload;" if unguarded else ""
    design = elaborate(tmp_path, f"""module probe(input logic ca, cb, rst, extra,
      input logic [7:0] d, output logic [7:0] captured);
      logic req, req1, req2, ack, ack1, ack2;
      logic [7:0] payload;
      always_ff @(posedge ca or posedge rst) begin
        if (rst) begin req <= 0; payload <= '0; ack1 <= 0; ack2 <= 0; end
        else begin
          ack1 <= ack; ack2 <= ack1;
          if (req == ack2) begin req <= ~req; payload <= d; end
        end
      end
      always_ff @(posedge cb or posedge rst) begin
        if (rst) begin req1 <= 0; req2 <= 0; ack <= 0; captured <= '0; end
        else begin
          req1 <= req; req2 <= req1;
          if (req2 != ack) begin captured <= payload; ack <= req2; end
          {extra}
        end
      end
    endmodule""")
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    candidates = [f for f in observed["CDC-014"]["findings"]
                  if f["source"]["name"] == "probe.payload" and f["destination"]["name"] == "probe.captured"]
    assert bool(candidates) is not unguarded
    if candidates:
        assert candidates[0]["status"] == "PASS" and candidates[0]["obligation"]
    crossing, = [f for f in observed["CDC-004"]["findings"] if f["source"]["name"] == "probe.payload"]
    assert (crossing["assessment"] == "PASS") is not unguarded
    assert (crossing["protection"] == "MAILBOX_TOPOLOGY") is not unguarded
    assert crossing["obligation_status"] == "OPEN"
    controls = [f for f in observed["CDC-010"]["findings"] if f["source"]["name"] == "probe.payload"]
    assert len(controls) == 1 and bool(controls[0]["control_candidates"]) is not unguarded


@pytest.mark.eda
@pytest.mark.parametrize("shape", ("gate", "mux", "latch_gate"))
def test_real_combinational_clock_driver_inventory(tmp_path, shape):
    """Report clock-gate or mux topology and fan-in, not glitch-free certification."""
    expressions = {"gate": "assign local_clk = ca & en;", "mux": "assign local_clk = en ? ca : cb;",
                   "latch_gate": "always_latch if (!ca) en_latched = en; assign local_clk = ca & en_latched;"}
    design = elaborate(tmp_path, f"""module probe(input logic ca, cb, en, d, output logic x, y);
      logic local_clk, en_latched;
      {expressions[shape]}
      always_ff @(posedge local_clk) begin x <= d; y <= ~d; end
    endmodule""")
    cfg = {"clock_domains": [{"clock": "ca"}, {"clock": "cb"}]}
    observed = {c["id"]: c for c in run_checks(design, cfg)["checks"]}
    item, = observed["CDC-013"]["findings"]
    assert item["status"] == "REVIEW" and item["receivers"] == ["probe.x", "probe.y"]
    assert item["logic_shapes"] == ["MUX" if shape == "mux" else "GATE"]
    assert item["declared_event_inputs"] == (["ca", "cb"] if shape == "mux" else ["ca"])
    assert "en" in item["other_boundary_inputs"]
    if shape == "latch_gate":
        assert any("Latch dataflow" in item for item in design.limitations)


@pytest.mark.eda
@pytest.mark.parametrize("matched", (False, True))
def test_real_fifo_storage_address_relationship(tmp_path, matched):
    """Separate Gray-counter exchange from actual pointer-indexed storage evidence."""
    index = "bb" if matched else "other"
    design = elaborate(tmp_path, f"""module probe(input logic ca, cb,
      input logic [7:0] d, output logic [7:0] q, output logic [3:0] seen_a, seen_b);
      logic [3:0] ba, bb, ga, gb, ga1, ga2, gb1, gb2, other;
      logic [7:0] mem [0:15];
      always_ff @(posedge ca) begin
        ba <= ba + 4'd1; ga <= ba ^ (ba >> 1);
        gb1 <= gb; gb2 <= gb1; mem[ba] <= d;
      end
      always_ff @(posedge cb) begin
        bb <= bb + 4'd1; gb <= bb ^ (bb >> 1);
        ga1 <= ga; ga2 <= ga1; other <= other + 4'd1;
        q <= mem[{index}];
      end
      assign seen_a = gb2; assign seen_b = ga2;
    endmodule""")
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    item, = observed["CDC-016"]["findings"]
    assert item["classification"] == ("DUAL_CLOCK_STORAGE_CANDIDATE" if matched else "RECIPROCAL_GRAY_ONLY")
    assert bool(item["storage"]) is matched and item["status"] == "REVIEW"
    if matched:
        assert item["storage"][0]["memory"] == "probe.mem"


@pytest.mark.eda
def test_real_synchronous_reset_synchronizer(tmp_path):
    """Observe direct stages under a declared synchronous reset, not an arbitrary enable."""
    design = elaborate(tmp_path, """module probe(input logic ca, cb, rst, d, output logic y);
      logic q, meta;
      always_ff @(posedge ca) q <= d;
      always_ff @(posedge cb) if (rst) meta <= 0; else meta <= q;
      always_ff @(posedge cb) if (rst) y <= 0; else y <= meta;
    endmodule""")
    # The helper intentionally does not attach intent; a fresh design built
    # from the real persisted AST with explicit intent must recognize the chain.
    cfg = {"clock_domains": [{"clock": "ca"}, {"clock": "cb", "reset": "rst", "reset_polarity": "active_high"}]}
    baseline = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert baseline["CDC-004"]["findings"][0]["protection"] == "NOT_ESTABLISHED"
    design = load_design(json.loads((tmp_path / "ast.json").read_text()), "probe", cfg)
    observed = {c["id"]: c for c in run_checks(design, cfg)["checks"]}
    assert observed["CDC-004"]["findings"][0]["protection"] == "DIRECT_CHAIN"
    assert not observed["CDC-005"]["findings"]


@pytest.mark.eda
@pytest.mark.parametrize("shared", (False, True))
def test_real_reassembly_of_synchronized_paths(tmp_path, shared):
    """Keep common-source reassembly visible without conflating independent data lanes."""
    second_source = "x" if shared else "y"
    design = elaborate(tmp_path, f"""module probe(input logic ca, cb, da, db, output logic [1:0] q);
      logic x, y, x1, x2, y1, y2;
      always_ff @(posedge ca) begin x <= da; y <= db; end
      always_ff @(posedge cb) begin
        x1 <= x; x2 <= x1; y1 <= {second_source}; y2 <= y1;
        q <= {{x2, y2}};
      end
    endmodule""")
    observed = {c["id"]: c for c in run_checks(design, {})["checks"]}
    assert bool(observed["CDC-011"]["findings"]) is shared
    if shared:
        item, = observed["CDC-011"]["findings"]
        assert item["shared_launches"] == ["probe.x"]
        assert item["receivers"] == ["probe.q"]


@pytest.mark.eda
@pytest.mark.parametrize("computed", (False, True))
def test_real_parameter_reset_and_procedural_wire(tmp_path, computed):
    """Qualify elaborated parameters and simple combinational aliasing through hierarchy."""
    expr = "d_i ^ mask" if computed else "d_i"
    design = elaborate(tmp_path, f"""module stage #(parameter logic ResetValue = 1'b0)
        (input logic clk, rst, d, output logic q);
      always_ff @(posedge clk or posedge rst) if (rst) q <= ResetValue; else q <= d;
    endmodule
    module probe(input logic ca, cb, rst, d, mask, output logic y);
      logic launch, d_i, alias_wire, meta;
      always_ff @(posedge ca) launch <= d;
      assign d_i = launch;
      always_comb alias_wire = {expr};
      stage u1 (.clk(cb), .rst(rst), .d(alias_wire), .q(meta));
      stage u2 (.clk(cb), .rst(rst), .d(meta), .q(y));
    endmodule""")
    result = run_checks(design, {})
    assert result["assessment_counts"]["PASS"] == (0 if computed else 1)
    assert result["crossing_count"] == 1


@pytest.mark.eda
@pytest.mark.parametrize("matched", (False, True))
def test_real_fifo_opaque_encoder_combinational_read(tmp_path, matched):
    """Require matching storage addresses even when the pointer encoding is unsupported."""
    index = "bb" if matched else "other"
    design = elaborate(tmp_path, f"""module probe(input logic ca, cb,
      input logic [7:0] d, output logic [7:0] q, output logic [3:0] seen_a, seen_b);
      logic [3:0] ba, bb, ga, gb, ga1, ga2, gb1, gb2, other;
      logic [7:0] mem [0:15];
      logic [7:0] data;
      function automatic logic [3:0] encode(input logic [3:0] v);
        return v + 4'd1;
      endfunction
      always_ff @(posedge ca) begin
        ba <= ba + 4'd1; ga <= encode(ba);
        gb1 <= gb; gb2 <= gb1; mem[ba] <= d;
      end
      assign data = mem[{index}];
      always_ff @(posedge cb) begin
        bb <= bb + 4'd1; gb <= encode(bb);
        ga1 <= ga; ga2 <= ga1; other <= other + 4'd1;
        q <= data;
      end
      assign seen_a = gb2; assign seen_b = ga2;
    endmodule""")
    result = run_checks(design, {})
    observed = {c["id"]: c for c in result["checks"]}
    assert not observed["CDC-015"]["findings"]
    assert bool(observed["CDC-016"]["findings"]) is matched
    assert result["assessment_counts"]["PASS"] == 0
    if matched:
        item, = observed["CDC-016"]["findings"]
        assert not item["encoding_recognized"]
        assert result["protection_counts"]["FIFO_STORAGE_CANDIDATE"] == 1
