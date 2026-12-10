// Formal property checker for demo_timing_recovery.
// Bound only by the explicit FPV source set; never part of functional RTL.


module demo_timing_recovery_assert_fpv (
  input logic clk_i,
  input logic rst_ni,
  input logic valid_o,
  input logic ready_i,
  input logic signed [15:0] i_o,
  input logic signed [15:0] q_o,
  input logic in_fire,
  input logic signed [63:0] base_q,
  input logic left_valid_q,
  input logic signed [63:0] target
);

  // Hold a pending output across every stalled clock edge.
  // Explicit one-cycle monitor; reset cancels any outstanding obligation.
  logic outputstable_pending = 1'b0;
  logic [31:0] outputstable_previous;
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      outputstable_pending <= 1'b0;
      outputstable_previous <= '0;
    end else begin
      outputstable_pending <= valid_o && !ready_i;
      outputstable_previous <= {i_o, q_o};
    end
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      OutputStable_A: assert (!outputstable_pending ||
          (valid_o && {i_o, q_o} == outputstable_previous));
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      OutputStable_C: cover (valid_o && !ready_i);
  end

  // The sample-indexed timeline cannot advance without an input transfer.
  // Explicit one-cycle monitor; reset cancels any outstanding obligation.
  logic timelinestable_pending = 1'b0;
  logic signed [63:0] timelinestable_previous;
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      timelinestable_pending <= 1'b0;
      timelinestable_previous <= '0;
    end else begin
      timelinestable_pending <= !in_fire;
      timelinestable_previous <= base_q;
    end
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      TimelineStable_A: assert (!timelinestable_pending ||
          (1'b1 && base_q == timelinestable_previous));
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      TimelineStable_C: cover (!in_fire);
  end

  // Every due interpolation point must remain on or ahead of the timeline.
  always @(posedge clk_i) begin
    if (rst_ni)
      NoMissedPoint_A: assert (!(in_fire && left_valid_q) || target >= base_q);
  end

  always @(posedge clk_i) begin
    if (rst_ni)
      NoMissedPoint_C: cover (in_fire && left_valid_q);
  end

endmodule : demo_timing_recovery_assert_fpv
