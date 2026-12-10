// Formal property checker for demo_gearbox.
// Bound only by the explicit FPV source set; never part of functional RTL.


module demo_gearbox_assert_fpv #(
  parameter int SampleBits = 32,
  parameter int Factor = 2,
  localparam int CountWidth = $clog2(Factor + 1)
) (
  input logic clk_i,
  input logic rst_ni,
  input logic word_valid_o,
  input logic word_ready_i,
  input logic [Factor*SampleBits-1:0] word_o,
  input logic [CountWidth-1:0] count_q
);

  // The gearbox retains ownership of a stalled packed word.
  // Explicit one-cycle monitor; reset cancels any outstanding obligation.
  logic wordstable_pending = 1'b0;
  logic [Factor*SampleBits-1:0] wordstable_previous;
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      wordstable_pending <= 1'b0;
      wordstable_previous <= '0;
    end else begin
      wordstable_pending <= word_valid_o && !word_ready_i;
      wordstable_previous <= word_o;
    end
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      WordStable_A: assert (!wordstable_pending ||
          (word_valid_o && word_o == wordstable_previous));
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      WordStable_C: cover (word_valid_o && !word_ready_i);
  end

  // The number of packed lanes must not exceed the packing factor.
  always @(posedge clk_i) begin
    if (rst_ni)
      CountRange_A: assert (count_q <= CountWidth'(Factor));
  end

  always @(posedge clk_i) begin
    if (rst_ni)
      CountRange_C: cover (1'b1);
  end

endmodule : demo_gearbox_assert_fpv
