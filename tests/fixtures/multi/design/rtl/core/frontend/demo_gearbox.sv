// Integer packing in the ADC domain. Lane zero is the earliest sample.
// A complete pending word is held until the async FIFO accepts it. A partial
// word persists across valid gaps and is discarded only by coordinated reset.
module demo_gearbox #(
  parameter int SampleBits = 32,
  parameter int Factor = 2,
  localparam int CountWidth = $clog2(Factor + 1)
) (
  input logic clk_i,
  input logic rst_ni,

  // One complex sample per accepted transfer.
  input  logic [SampleBits-1:0] data_i,
  input  logic valid_i,
  output logic ready_o,

  // Packed FIFO write word, held stable until accepted.
  output logic [Factor*SampleBits-1:0] word_o,
  output logic word_valid_o,
  input  logic word_ready_i
);
  logic [CountWidth-1:0] count_d, count_q;
  logic [Factor*SampleBits-1:0] data_q;

  assign word_o = data_q;
  assign word_valid_o = count_q == CountWidth'(Factor);
  assign ready_o = !word_valid_o || word_ready_i;

  //////////////////
  // Lane control //
  //////////////////

  always_comb begin
    count_d = count_q;
    if (ready_o) begin
      if (valid_i) begin
        // A FIFO pop and a new lane zero may occur on the same edge.
        count_d = word_valid_o ? CountWidth'(1) : count_q + 1'b1;
      end else if (word_valid_o) begin
        count_d = '0;
      end
    end
  end

  fx_prim_ff #(
    .Width(CountWidth)
  ) u_count (
    .clk_i,
    .rst_ni,
    .d_i(count_d),
    .q_o(count_q)
  );

  //////////////
  // Datapath //
  //////////////

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      data_q <= '0;
    end else if (ready_o && valid_i) begin
      if (word_valid_o) begin
        data_q[0 +: SampleBits] <= data_i;
      end else begin
        data_q[int'(count_q)*SampleBits +: SampleBits] <= data_i;
      end
    end
  end

endmodule : demo_gearbox
