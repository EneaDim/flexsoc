// Leading or trailing zero count. An all-zero input returns Width.
module fx_prim_lzc #(
  parameter int unsigned Width = 8,
  parameter bit Leading = 1'b1,
  localparam int unsigned CountWidth = (Width > 0) ? $clog2(Width + 1) : 1
) (
  input  logic [Width-1:0]      in_i,
  output logic [CountWidth-1:0] count_o,
  output logic                  empty_o
);

  if (Width == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_lzc: Width must be positive");
  end

  // Scan from the selected end; retain the first set-bit distance.
  always_comb begin
    count_o = CountWidth'(Width);
    for (int unsigned offset = 0; offset < Width; offset++) begin
      if ((count_o == CountWidth'(Width)) &&
          in_i[Leading ? Width - 1 - offset : offset]) begin
        count_o = CountWidth'(offset);
      end
    end
  end

  assign empty_o = (in_i == '0);

endmodule
