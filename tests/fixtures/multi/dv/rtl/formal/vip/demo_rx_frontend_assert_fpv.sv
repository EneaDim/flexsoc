// Formal property checker for demo_rx_frontend.
// Bound only by the explicit FPV source set; never part of functional RTL.


module demo_rx_frontend_assert_fpv (
  input logic clk_adc_i,
  input logic rst_adc_ni,
  input logic fault_adc_o,
  input logic tx_rready,
  input logic loopback_i
);

  // An ADC loss invalidates the epoch until reset.
  logic previous_fault = 1'b0;
  always_ff @(posedge clk_adc_i or negedge rst_adc_ni) begin
    if (!rst_adc_ni) previous_fault <= 1'b0;
    else previous_fault <= fault_adc_o;
  end
  always @(posedge clk_adc_i) begin
    if (rst_adc_ni)
      LossSticky_A: assert (!previous_fault || fault_adc_o);
  end
  always @(posedge clk_adc_i) begin
    if (rst_adc_ni)
      LossSticky_C: cover (fault_adc_o);
  end

  // TX FIFO reads are permitted only when loopback is selected.
  always @(posedge clk_adc_i) begin
    if (rst_adc_ni)
      SourceExclusive_A: assert (!tx_rready || loopback_i);
  end

  always @(posedge clk_adc_i) begin
    if (rst_adc_ni)
      SourceExclusive_C: cover (tx_rready);
  end

endmodule : demo_rx_frontend_assert_fpv
