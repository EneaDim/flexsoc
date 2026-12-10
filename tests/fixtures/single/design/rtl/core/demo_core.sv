// Single-clock adaptive FIR equalizer: software-visible CSR boundary.
// Generated register files and transport adapters remain owned by FlexSoC.
module demo_core
  import demo_reg_pkg::*;
#(
  parameter int NumTaps = 8
) (
  input logic clk_i,
  input logic rst_ni,

  // Register-bank interface (types generated from the authored HJSON).
  input  demo_reg2hw_t reg2hw,
  output demo_hw2reg_t hw2reg,

  // Signed sample input and equalized output, both S(16,15).
  input  logic signed [15:0] sample_i,
  input  logic sample_valid_i,
  output logic sample_ready_o,
  output logic signed [15:0] result_o,
  output logic result_valid_o,
  input  logic result_ready_i
);
  // The fixed register-map capacity is eight taps; smaller cores zero-pad.
  logic signed [17:0] init_taps[8], active_taps[8], snapshot_taps_q[8];
  logic busy, commit_req, snapshot_req, commit, snapshot, nonzero, error_q;
  logic [31:0] samples, updates, clips;
  logic [31:0] samples_q, updates_q, clips_q;
  logic [15:0] result_q;

  //////////////////////////
  // CSR command decoding //
  //////////////////////////

  // Shadow registers can be programmed while the datapath is running.
  // Only an accepted idle COMMIT applies the complete active configuration.
  assign init_taps[0] = $signed(reg2hw.tap_init_0.q);
  assign init_taps[1] = $signed(reg2hw.tap_init_1.q);
  assign init_taps[2] = $signed(reg2hw.tap_init_2.q);
  assign init_taps[3] = $signed(reg2hw.tap_init_3.q);
  assign init_taps[4] = $signed(reg2hw.tap_init_4.q);
  assign init_taps[5] = $signed(reg2hw.tap_init_5.q);
  assign init_taps[6] = $signed(reg2hw.tap_init_6.q);
  assign init_taps[7] = $signed(reg2hw.tap_init_7.q);

  always_comb begin
    nonzero = 1'b0;
    for (int k = 0; k < NumTaps; k++) begin
      nonzero |= (init_taps[k] != 18'sd0);
    end
  end

  // The external COMMAND register presents write data and strobe at the
  // accepted bus write edge. This preserves immediate readback on all buses.
  assign commit_req = reg2hw.command.commit.qe && reg2hw.command.commit.q;
  assign snapshot_req = reg2hw.command.snapshot.qe && reg2hw.command.snapshot.q;
  assign commit = commit_req && !snapshot_req && !busy &&
                  (!reg2hw.ctrl.adapt.q || nonzero) &&
                  (reg2hw.target_power.q <= 32'd1073741824) &&
                  (reg2hw.power_threshold.q <= 32'd1073741824);
  assign snapshot = snapshot_req && !commit_req && !busy;

  ///////////////////////
  // Equalizer datapath //
  ///////////////////////

  demo_equalizer #(
    .NumTaps(NumTaps)
  ) u_equalizer (
    .clk_i,
    .rst_ni,

    .commit_i     (commit),
    .enable_i     (reg2hw.ctrl.en.q),
    .adapt_i      (reg2hw.ctrl.adapt.q),
    .step_shift_i (reg2hw.adapt_cfg.step_shift.q),
    .loop_shift_i (reg2hw.adapt_cfg.loop_shift.q),
    .power_shift_i(reg2hw.adapt_cfg.power_shift.q),
    .target_i     (reg2hw.target_power.q),
    .threshold_i  (reg2hw.power_threshold.q),
    .taps_i       (init_taps),

    .sample_i,
    .sample_valid_i,
    .sample_ready_o,
    .result_o,
    .result_valid_o,
    .result_ready_i,

    .busy_o   (busy),
    .taps_o   (active_taps),
    .samples_o(samples),
    .updates_o(updates),
    .clips_o  (clips)
  );

  //////////////////////////
  // Snapshot and status  //
  //////////////////////////

  // Snapshot readback is coherent across arbitrary software bus latency.
  // Rejected commands set the sticky error; an accepted commit clears it.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      error_q   <= 1'b0;
      samples_q <= '0;
      updates_q <= '0;
      clips_q   <= '0;
      result_q  <= '0;
      for (int k = 0; k < 8; k++) begin
        snapshot_taps_q[k] <= '0;
      end
    end else begin
      if (commit) begin
        error_q <= 1'b0;
      end else if ((commit_req && !commit) || (snapshot_req && !snapshot)) begin
        error_q <= 1'b1;
      end
      if (snapshot) begin
        for (int k = 0; k < 8; k++) begin
          snapshot_taps_q[k] <= active_taps[k];
        end
        samples_q <= samples;
        updates_q <= updates;
        clips_q   <= clips;
        result_q  <= result_o;
      end
    end
  end

  // Explicit default assignment covers unused generated package members.
  always_comb begin
    hw2reg = '0;
    hw2reg.status.busy.d    = busy;
    hw2reg.status.error.d   = error_q;
    hw2reg.tap_active_0.d   = snapshot_taps_q[0];
    hw2reg.tap_active_1.d   = snapshot_taps_q[1];
    hw2reg.tap_active_2.d   = snapshot_taps_q[2];
    hw2reg.tap_active_3.d   = snapshot_taps_q[3];
    hw2reg.tap_active_4.d   = snapshot_taps_q[4];
    hw2reg.tap_active_5.d   = snapshot_taps_q[5];
    hw2reg.tap_active_6.d   = snapshot_taps_q[6];
    hw2reg.tap_active_7.d   = snapshot_taps_q[7];
    hw2reg.last_result.d    = result_q;
    hw2reg.sample_count.d   = samples_q;
    hw2reg.update_count.d   = updates_q;
    hw2reg.sat_count.d      = clips_q;
  end

  // Elaboration contract: the public CSR map has fixed maximum capacity.
  initial begin
    if (!(NumTaps >= 1 && NumTaps <= 8)) begin
      $fatal(1, "NumTaps must be 1..8");
    end
  end
endmodule : demo_core
