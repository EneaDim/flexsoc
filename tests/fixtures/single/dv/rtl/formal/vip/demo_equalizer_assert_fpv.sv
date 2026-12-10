// Formal property checker for demo_equalizer.
// Bound only by the explicit FPV source set; never part of functional RTL.


module demo_equalizer_assert_fpv #(
  parameter int NumTaps = 8
) (
  input logic clk_i,
  input logic rst_ni,
  input logic result_valid_o,
  input logic result_ready_i,
  input logic signed [15:0] result_o,
  input int unsigned index_q,
  input logic commit_i,
  input logic busy_o
);

  // Hold a pending output across every stalled clock edge.
  // Explicit one-cycle monitor; reset cancels any outstanding obligation.
  logic outputstable_pending = 1'b0;
  logic signed [15:0] outputstable_previous;
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      outputstable_pending <= 1'b0;
      outputstable_previous <= '0;
    end else begin
      outputstable_pending <= result_valid_o && !result_ready_i;
      outputstable_previous <= result_o;
    end
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      OutputStable_A: assert (!outputstable_pending ||
          (result_valid_o && result_o == outputstable_previous));
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      OutputStable_C: cover (result_valid_o && !result_ready_i);
  end

  // The folded scheduler must address only elaborated taps.
  always @(posedge clk_i) begin
    if (rst_ni)
      TapIndex_A: assert (index_q < NumTaps);
  end

  // The CSR boundary must issue a commit only while the core is idle.
  always @(posedge clk_i) begin
    if (rst_ni)
      CommitIdle_A: assert (!commit_i || !busy_o);
  end

  always @(posedge clk_i) begin
    if (rst_ni)
      TapIndex_C: cover (1'b1);
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      CommitIdle_C: cover (commit_i);
  end

endmodule : demo_equalizer_assert_fpv
