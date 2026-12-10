// Rising and falling edge indication for a synchronous input.
// Track the input even while disabled; enable gates only the indications.
module fx_prim_edge_detect (
  input  logic clk_i,
  input  logic rst_ni,
  input  logic en_i,
  input  logic serial_i,
  output logic r_edge_o,
  output logic f_edge_o
);

  logic serial_q;

  fx_prim_ff u_history (
    .clk_i,
    .rst_ni,
    .d_i(serial_i),
    .q_o(serial_q)
  );

  assign r_edge_o = en_i && serial_i && !serial_q;
  assign f_edge_o = en_i && !serial_i && serial_q;

endmodule
