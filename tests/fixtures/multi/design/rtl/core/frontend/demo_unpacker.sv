// Consume a FIFO word only after all of its lanes have been accepted.
// The FIFO retains ownership of word_i until the final lane handshake.
module demo_unpacker #(
  parameter int SampleBits = 32,
  parameter int Factor = 2,
  localparam int LaneWidth = Factor > 1 ? $clog2(Factor) : 1
) (
  input logic clk_i,
  input logic rst_ni,

  // FIFO read word.
  input  logic [Factor*SampleBits-1:0] word_i,
  input  logic word_valid_i,
  output logic word_ready_o,

  // Ordered sample stream.
  output logic [SampleBits-1:0] data_o,
  output logic valid_o,
  input  logic ready_i
);
  logic [LaneWidth-1:0] lane_d, lane_q;

  assign data_o = word_i[int'(lane_q)*SampleBits +: SampleBits];
  assign valid_o = word_valid_i;
  assign word_ready_o = valid_o && ready_i && (lane_q == LaneWidth'(Factor - 1));

  // Advance exactly once per accepted lane, including Factor == 1.
  always_comb begin
    lane_d = lane_q;
    if (valid_o && ready_i) begin
      lane_d = word_ready_o ? '0 : lane_q + 1'b1;
    end
  end

  fx_prim_ff #(
    .Width(LaneWidth)
  ) u_lane (
    .clk_i,
    .rst_ni,
    .d_i(lane_d),
    .q_o(lane_q)
  );

endmodule : demo_unpacker
