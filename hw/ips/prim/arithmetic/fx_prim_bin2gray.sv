// Combinational binary-to-reflected-Gray conversion.
module fx_prim_bin2gray #(
  parameter int unsigned Width = 8
) (
  input  logic [Width-1:0] binary_i,
  output logic [Width-1:0] gray_o
);

  if (Width == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_bin2gray: Width must be positive");
  end

  assign gray_o = binary_i ^ (binary_i >> 1);

endmodule
