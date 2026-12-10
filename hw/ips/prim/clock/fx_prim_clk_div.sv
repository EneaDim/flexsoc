// Emit a one-input-cycle pulse every Ratio enabled clock edges.
// This is a clock-enable pulse generator, not a 50-percent-duty-cycle clock.
// Change testmode only while the input clock is stopped to avoid glitches.
module fx_prim_clk_div #(
  parameter int unsigned Ratio = 4,
  localparam int unsigned CountWidth = (Ratio > 1) ? $clog2(Ratio) : 1
) (
  input  logic clk_i,
  input  logic rst_ni,
  input  logic testmode_i,
  input  logic en_i,
  output logic clk_o
);

  if (Ratio == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_clk_div: Ratio must be positive");
  end

  logic [CountWidth-1:0] count_q;
  logic pulse_q;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      count_q <= '0;
      pulse_q <= 1'b0;
    end else begin
      pulse_q <= 1'b0;
      if (en_i) begin
        if (count_q == CountWidth'(Ratio - 1)) begin
          count_q <= '0;
          pulse_q <= 1'b1;
        end else begin
          count_q <= count_q + 1'b1;
        end
      end
    end
  end

  assign clk_o = testmode_i ? clk_i : pulse_q;

endmodule
