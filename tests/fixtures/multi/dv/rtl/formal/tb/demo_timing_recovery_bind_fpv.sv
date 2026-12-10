// Explicit FPV binding for demo_timing_recovery; connections are in the target scope.

bind demo_timing_recovery demo_timing_recovery_assert_fpv u_demo_timing_recovery_assert_fpv (
  .clk_i(clk_i),
  .rst_ni(rst_ni),
  .valid_o(valid_o),
  .ready_i(ready_i),
  .i_o(i_o),
  .q_o(q_o),
  .in_fire(in_fire),
  .base_q(base_q),
  .left_valid_q(left_valid_q),
  .target(target)
);
