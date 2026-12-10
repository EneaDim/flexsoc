// Bitwise set/clear flip-flop. Synchronous clear wins if both are asserted.
// Bits with neither control asserted retain their previous value.
module fx_prim_ff_sr #(
  parameter int unsigned Width = 1,
  parameter logic [Width-1:0] ResetValue = '0
) (
  input  logic             clk_i,
  input  logic             rst_ni,
  input  logic [Width-1:0] set_i,
  input  logic [Width-1:0] rst_i,
  output logic [Width-1:0] q_o
);

  if (Width == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_ff_sr: Width must be positive");
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      q_o <= ResetValue;
    end else begin
      q_o <= (q_o | set_i) & ~rst_i;
    end
  end

endmodule
