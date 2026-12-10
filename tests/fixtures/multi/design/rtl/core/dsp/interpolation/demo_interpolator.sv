// Linear interpolation for a complex sample using one common Q20 fraction.
// A signed 17-bit delta is required even though each endpoint is 16 bits.
module demo_interpolator (
  input  logic signed [15:0] left_i_i,
  input  logic signed [15:0] left_q_i,
  input  logic signed [15:0] right_i_i,
  input  logic signed [15:0] right_q_i,
  input  logic        [19:0] fraction_i,
  output logic signed [15:0] interp_i_o,
  output logic signed [15:0] interp_q_o
);
  import demo_fixed_pkg::wide_t;
  import demo_fixed_pkg::rne;
  import demo_fixed_pkg::sat;

  logic signed [20:0] mu;
  logic signed [16:0] delta_i, delta_q;
  logic signed [37:0] product_i, product_q;

  // Zero-extend the unsigned fraction before using it as a signed operand.
  assign mu = $signed({1'b0, fraction_i});
  assign delta_i = 17'(right_i_i) - 17'(left_i_i);
  assign delta_q = 17'(right_q_i) - 17'(left_q_i);
  assign product_i = delta_i * mu;
  assign product_q = delta_q * mu;

  // RNE is applied to the delta, not the final sum (important at ties).
  assign interp_i_o = 16'(sat(wide_t'(left_i_i) + rne(wide_t'(product_i), 20), 16));
  assign interp_q_o = 16'(sat(wide_t'(left_q_i) + rne(wide_t'(product_q), 20), 16));
endmodule : demo_interpolator
