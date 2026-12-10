// Combinational reflected-Gray-to-binary conversion.
module fx_prim_gray2bin #(
  parameter int unsigned Width = 8
) (
  input  logic [Width-1:0] gray_i,
  output logic [Width-1:0] binary_o
);

  if (Width == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_gray2bin: Width must be positive");
  end

  for (genvar bit_idx = 0; bit_idx < Width; bit_idx++) begin : gen_binary
    assign binary_o[bit_idx] = ^gray_i[Width-1:bit_idx];
  end

endmodule
