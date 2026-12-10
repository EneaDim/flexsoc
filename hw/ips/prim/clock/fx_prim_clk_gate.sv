// Glitch-free clock gate. Capture functional/test enable only while the clock
// is low; implementation may replace this latch-and-AND with a native ICG.
module fx_prim_clk_gate (
  input  logic clk_i,
  input  logic en_i,
  input  logic test_en_i,
  output logic clk_o
);

  logic enable_q;

  always_latch begin
    if (!clk_i) begin
      enable_q <= en_i || test_en_i;
    end
  end

  assign clk_o = clk_i && enable_q;

endmodule
