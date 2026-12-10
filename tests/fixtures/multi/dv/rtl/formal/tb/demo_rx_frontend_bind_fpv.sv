// Explicit FPV binding for demo_rx_frontend; connections are in the target scope.

bind demo_rx_frontend demo_rx_frontend_assert_fpv u_demo_rx_frontend_assert_fpv (
  .clk_adc_i(clk_adc_i),
  .rst_adc_ni(rst_adc_ni),
  .fault_adc_o(fault_adc_o),
  .tx_rready(tx_rready),
  .loopback_i(loopback_i)
);
