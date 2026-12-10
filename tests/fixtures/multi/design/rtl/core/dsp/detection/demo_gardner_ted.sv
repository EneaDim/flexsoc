// Non-data-aided complex Gardner detector. The output has 30 fraction bits.
// e = (previous - current) dot midpoint; the first symbol has no predecessor.
module demo_gardner_ted (
  input  logic previous_valid_i,
  input  logic signed [15:0] previous_i_i,
  input  logic signed [15:0] previous_q_i,
  input  logic signed [15:0] current_i_i,
  input  logic signed [15:0] current_q_i,
  input  logic signed [15:0] midpoint_i_i,
  input  logic signed [15:0] midpoint_q_i,
  output logic signed [63:0] error_o
);
  import demo_fixed_pkg::wide_t;

  logic signed [16:0] delta_i, delta_q;
  logic signed [32:0] product_i, product_q;

  assign delta_i = 17'(previous_i_i) - 17'(current_i_i);
  assign delta_q = 17'(previous_q_i) - 17'(current_q_i);
  assign product_i = delta_i * midpoint_i_i;
  assign product_q = delta_q * midpoint_q_i;
  // Extend each product before summing so that no 33-bit carry is lost.
  assign error_o = previous_valid_i ? wide_t'(product_i) + wide_t'(product_q) : 64'sd0;
endmodule : demo_gardner_ted
