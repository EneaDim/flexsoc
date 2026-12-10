// Authored IP property: CSR interrupt enable masks each reported interrupt.
module ethernet_irq_assert_fpv (
  input logic clk_i, rst_ni,
  input ethernet_reg_pkg::ethernet_reg2hw_t reg2hw,
  input logic intr_tx_underflow_o, intr_rx_bad_frame_o, intr_rx_bad_fcs_o
);
  always @(posedge clk_i) begin
    if (rst_ni)
      TxIrqMask_A: assert (intr_tx_underflow_o ==
          (reg2hw.intr_state.tx_underflow.q & reg2hw.intr_enable.tx_underflow.q));
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      RxBadIrqMask_A: assert (intr_rx_bad_frame_o ==
          (reg2hw.intr_state.rx_bad_frame.q & reg2hw.intr_enable.rx_bad_frame.q));
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      RxFcsIrqMask_A: assert (intr_rx_bad_fcs_o ==
          (reg2hw.intr_state.rx_bad_fcs.q & reg2hw.intr_enable.rx_bad_fcs.q));
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      TxIrqMask_C: cover (intr_tx_underflow_o);
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      RxBadIrqMask_C: cover (intr_rx_bad_frame_o);
  end
  always @(posedge clk_i) begin
    if (rst_ni)
      RxFcsIrqMask_C: cover (intr_rx_bad_fcs_o);
  end
endmodule
