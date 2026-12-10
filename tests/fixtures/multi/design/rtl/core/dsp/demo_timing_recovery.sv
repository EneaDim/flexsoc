// Complex Gardner timing recovery on an accepted-sample time axis.
//
// A newly accepted sample completes the half-open interpolation interval
// [n-1,n). At most one midpoint or symbol event can lie in that interval.
// The output is elastic: stalling it also stalls the input timeline and loop.
module demo_timing_recovery #(
  parameter int SamplesPerSymbol = 4
) (
  input logic clk_i,
  input logic rst_ni,

  // Local DSP-domain configuration, committed once per reset epoch.
  input logic commit_i,
  input logic configured_i,
  input logic fault_i,
  input logic enable_i,
  input logic [4:0] kp_shift_i,
  input logic [4:0] ki_shift_i,
  input logic [31:0] phase_i,
  input logic [31:0] frequency_i,
  input logic [31:0] integral_limit_i,
  input logic [31:0] step_limit_i,

  // Complex ADC sample stream and recovered symbol stream.
  input  logic signed [15:0] i_i,
  input  logic signed [15:0] q_i,
  input  logic valid_i,
  output logic ready_o,
  output logic signed [15:0] i_o,
  output logic signed [15:0] q_o,
  output logic valid_o,
  input  logic ready_i,

  // Live telemetry for atomic CSR snapshot.
  output logic [31:0] symbols_o,
  output logic signed [63:0] error_o,
  output logic signed [63:0] integral_o,
  output logic signed [63:0] position_o
);
  import demo_fixed_pkg::wide_t;

  localparam wide_t Unit = 64'sd1048576;
  logic enabled_q, left_valid_q, previous_valid_q, midpoint_pending_q;
  logic [4:0] kp_q, ki_q;
  wide_t integral_limit_q, step_limit_q;
  wide_t base_q, next_symbol_q, next_midpoint_q;
  logic signed [15:0] left_i_q, left_q_q;
  logic signed [15:0] previous_i_q, previous_q_q, mid_i_q, mid_q_q;
  wide_t target, error_next, integral_next, correction, next_symbol, next_midpoint;
  logic [19:0] fraction;
  logic signed [15:0] interp_i, interp_q;
  logic in_fire, point_due, symbol_due;

  ///////////////////////
  // Sample scheduling //
  ///////////////////////

  assign ready_o = configured_i && !fault_i && !commit_i && (!valid_o || ready_i);
  assign in_fire = valid_i && ready_o;
  assign target = midpoint_pending_q ? next_midpoint_q : next_symbol_q;
  assign point_due = left_valid_q && (target >= base_q) && (target < base_q + Unit);
  assign symbol_due = point_due && !midpoint_pending_q;
  assign fraction = point_due ? 20'(target - base_q) : 20'd0;

  ///////////////////////
  // DSP datapath      //
  ///////////////////////

  demo_interpolator u_interpolator (
    .left_i_i  (left_i_q),
    .left_q_i  (left_q_q),
    .right_i_i (i_i),
    .right_q_i (q_i),
    .fraction_i(fraction),
    .interp_i_o(interp_i),
    .interp_q_o(interp_q)
  );

  demo_gardner_ted u_ted (
    .previous_valid_i(previous_valid_q),
    .previous_i_i    (previous_i_q),
    .previous_q_i    (previous_q_q),
    .current_i_i     (interp_i),
    .current_q_i     (interp_q),
    .midpoint_i_i    (mid_i_q),
    .midpoint_q_i    (mid_q_q),
    .error_o         (error_next)
  );

  demo_loop_filter u_loop_filter (
    .enable_i        (enabled_q),
    .kp_shift_i      (kp_q),
    .ki_shift_i      (ki_q),
    .error_i         (error_next),
    .integral_i      (integral_o),
    .integral_limit_i(integral_limit_q),
    .step_limit_i    (step_limit_q),
    .integral_o      (integral_next),
    .correction_o    (correction)
  );

  demo_nco #(
    .SamplesPerSymbol(SamplesPerSymbol)
  ) u_nco (
    .position_i  (target),
    .correction_i(correction),
    .symbol_o    (next_symbol),
    .midpoint_o  (next_midpoint)
  );

  ////////////////////////
  // Configuration state //
  ////////////////////////

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      enabled_q        <= 1'b0;
      kp_q             <= '0;
      ki_q             <= '0;
      integral_limit_q <= '0;
      step_limit_q     <= '0;
    end else if (commit_i) begin
      enabled_q        <= enable_i;
      kp_q             <= kp_shift_i;
      ki_q             <= ki_shift_i;
      integral_limit_q <= wide_t'({1'b0, integral_limit_i});
      step_limit_q     <= wide_t'({1'b0, step_limit_i});
    end
  end

  ////////////////////////////////
  // Timeline and symbol history //
  ////////////////////////////////

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      base_q             <= '0;
      next_symbol_q      <= '0;
      next_midpoint_q    <= '0;
      left_valid_q       <= 1'b0;
      previous_valid_q   <= 1'b0;
      midpoint_pending_q <= 1'b0;
      left_i_q           <= '0;
      left_q_q           <= '0;
      previous_i_q       <= '0;
      previous_q_q       <= '0;
      mid_i_q            <= '0;
      mid_q_q            <= '0;
      symbols_o          <= '0;
      error_o            <= '0;
      integral_o         <= '0;
      position_o         <= '0;
    end else if (commit_i) begin
      next_symbol_q <= wide_t'({1'b0, phase_i});
      integral_o    <= wide_t'($signed(frequency_i));
    end else if (in_fire) begin
      left_i_q     <= i_i;
      left_q_q     <= q_i;
      left_valid_q <= 1'b1;
      if (left_valid_q) begin
        base_q <= base_q + Unit;
      end
      if (point_due && midpoint_pending_q) begin
        // The intermediate point does not produce an output transaction.
        mid_i_q            <= interp_i;
        mid_q_q            <= interp_q;
        midpoint_pending_q <= 1'b0;
      end else if (symbol_due) begin
        // All loop state and the next two positions share this event enable.
        previous_i_q       <= interp_i;
        previous_q_q       <= interp_q;
        previous_valid_q   <= 1'b1;
        error_o            <= error_next;
        integral_o         <= integral_next;
        position_o         <= target;
        next_symbol_q      <= next_symbol;
        next_midpoint_q    <= next_midpoint;
        midpoint_pending_q <= 1'b1;
        symbols_o          <= symbols_o + 1'b1;
      end
    end
  end

  //////////////////////////
  // Elastic output stage //
  //////////////////////////

  // A synchronized fault closes the acquisition but cannot withdraw a
  // pending output. Software discards the entire failed epoch.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      valid_o <= 1'b0;
      i_o     <= '0;
      q_o     <= '0;
    end else if (!commit_i) begin
      if (valid_o && ready_i) begin
        valid_o <= 1'b0;
      end
      if (in_fire && symbol_due) begin
        i_o     <= interp_i;
        q_o     <= interp_q;
        valid_o <= 1'b1;
      end
    end
  end

endmodule : demo_timing_recovery
