// Schedule the next symbol and its midpoint on the accepted-sample Q20 axis.
// The controller commits both positions atomically on a symbol event.
module demo_nco #(
  parameter int SamplesPerSymbol = 4
) (
  input  logic signed [63:0] position_i,
  input  logic signed [63:0] correction_i,
  output logic signed [63:0] symbol_o,
  output logic signed [63:0] midpoint_o
);
  import demo_fixed_pkg::wide_t;
  localparam wide_t Unit = 64'sd1048576;

  assign symbol_o = position_i + wide_t'(SamplesPerSymbol) * Unit + correction_i;
  // Arithmetic shift floors the midpoint in integer Q20 units.
  assign midpoint_o = (position_i + symbol_o) >>> 1;
endmodule : demo_nco
