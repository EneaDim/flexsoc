// Two-flop synchronizer for independent single-bit signals or Gray-coded buses.
// Do not use this primitive to transfer arbitrary multi-bit binary data.
module fx_prim_ff_2sync #(
  parameter int unsigned Width = 1,
  parameter logic [Width-1:0] ResetValue = '0
) (
  input  logic             clk_i,
  input  logic             rst_ni,
  input  logic [Width-1:0] d_i,
  output logic [Width-1:0] q_o
);

  if (Width == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_ff_2sync: Width must be positive");
  end

  (* async_reg = "true" *) logic [Width-1:0] sync_first_q, sync_second_q;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      sync_first_q  <= ResetValue;
      sync_second_q <= ResetValue;
    end else begin
      sync_first_q  <= d_i;
      sync_second_q <= sync_first_q;
    end
  end

  assign q_o = sync_second_q;

endmodule
