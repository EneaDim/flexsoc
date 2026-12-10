// Formal property checker for demo_unpacker.
// Bound only by the explicit FPV source set; never part of functional RTL.


module demo_unpacker_assert_fpv #(
  parameter int SampleBits = 32,
  parameter int Factor = 2,
  localparam int LaneWidth = Factor > 1 ? $clog2(Factor) : 1
) (
  input logic clk_i,
  input logic rst_ni,
  input logic [LaneWidth-1:0] lane_q,
  input logic valid_o,
  input logic ready_i,
  input logic [SampleBits-1:0] data_o
);

  // The unpacker may address only lanes present in the FIFO word.
  always @(posedge clk_i) begin
    if (rst_ni)
      LaneRange_A: assert (lane_q <= LaneWidth'(Factor - 1));
  end

  // A stalled output must remain stable; the FIFO owns the input word.
  // Explicit one-cycle monitor; reset cancels any outstanding obligation.
  logic samplestable_pending = 1'b0;
  logic [SampleBits-1:0] samplestable_previous;
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      samplestable_pending <= 1'b0;
      samplestable_previous <= '0;
    end else begin
      samplestable_pending <= valid_o && !ready_i;
      samplestable_previous <= data_o;
    end
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      SampleStable_A: assert (!samplestable_pending ||
          (valid_o && data_o == samplestable_previous));
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      SampleStable_C: cover (valid_o && !ready_i);
  end

  always @(posedge clk_i) begin
    if (rst_ni)
      LaneRange_C: cover (1'b1);
  end

endmodule : demo_unpacker_assert_fpv
