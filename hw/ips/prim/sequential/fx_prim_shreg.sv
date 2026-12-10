// Serial-in shift register. The oldest bit appears on the serial output.
module fx_prim_shreg #(
  parameter int unsigned Width = 8
) (
  input  logic             clk_i,
  input  logic             rst_ni,
  input  logic             en_i,
  input  logic             serial_i,
  output logic [Width-1:0] pdata_o,
  output logic             serial_o
);

  if (Width == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_shreg: Width must be positive");
  end

  logic [Width-1:0] shift_q;

  // A shift expression also supports Width=1 without a negative part-select.
  always_ff @(posedge clk_i) begin
    if (!rst_ni) begin
      shift_q <= '0;
    end else if (en_i) begin
      shift_q <= (shift_q << 1) | Width'(serial_i);
    end
  end

  assign pdata_o = shift_q;
  assign serial_o = shift_q[Width-1];

endmodule
