// Saturating up/down counter. Clear takes priority over enable.
// A step that would overflow or underflow clamps on the same clock edge.
module fx_prim_counter #(
  parameter int unsigned Width = 4,
  parameter logic [Width-1:0] ResetValue = '0
) (
  input  logic             clk_i,
  input  logic             rst_ni,
  input  logic             en_i,
  input  logic             clr_i,
  input  logic             up_down_i,
  input  logic [Width-1:0] step_i,
  input  logic [Width-1:0] tc_val_i,
  output logic [Width-1:0] val_o,
  output logic             tc_o
);

  if (Width == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_counter: Width must be positive");
  end

  logic [Width-1:0] count_q, count_d;
  logic [Width:0] sum;

  //////////////////
  // Count control //
  //////////////////

  assign sum = {1'b0, count_q} + {1'b0, step_i};

  always_comb begin
    count_d = count_q;
    if (clr_i) begin
      count_d = '0;
    end else if (en_i) begin
      if (up_down_i) begin
        count_d = sum[Width] ? '1 : sum[Width-1:0];
      end else begin
        count_d = (step_i > count_q) ? '0 : count_q - step_i;
      end
    end
  end

  fx_prim_ff #(
    .Width     (Width),
    .ResetValue(ResetValue)
  ) u_count (
    .clk_i,
    .rst_ni,
    .d_i(count_d),
    .q_o(count_q)
  );

  assign val_o = count_q;
  assign tc_o = (count_q == tc_val_i);

endmodule
