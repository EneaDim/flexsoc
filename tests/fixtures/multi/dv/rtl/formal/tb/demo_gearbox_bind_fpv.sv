// Explicit FPV binding for demo_gearbox; connections are in the target scope.

bind demo_gearbox demo_gearbox_assert_fpv #(
  .SampleBits(SampleBits),
  .Factor(Factor)
) u_demo_gearbox_assert_fpv (
  .clk_i(clk_i),
  .rst_ni(rst_ni),
  .word_valid_o(word_valid_o),
  .word_ready_i(word_ready_i),
  .word_o(word_o),
  .count_q(count_q)
);
