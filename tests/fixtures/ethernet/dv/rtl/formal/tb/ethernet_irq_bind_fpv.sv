// Explicitly bind only in the FORMAL source set.
bind ethernet_core ethernet_irq_assert_fpv u_ethernet_irq_assert_fpv (
  .clk_i(clk_i), .rst_ni(rst_ni), .reg2hw(reg2hw),
  .intr_tx_underflow_o(intr_tx_underflow_o), .intr_rx_bad_frame_o(intr_rx_bad_frame_o),
  .intr_rx_bad_fcs_o(intr_rx_bad_fcs_o)
);
