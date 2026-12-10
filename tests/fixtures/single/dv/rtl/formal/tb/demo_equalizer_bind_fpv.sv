// Explicit FPV binding for demo_equalizer; connections are in the target scope.

bind demo_equalizer demo_equalizer_assert_fpv #(
  .NumTaps(NumTaps)
) u_demo_equalizer_assert_fpv (
  .clk_i(clk_i),
  .rst_ni(rst_ni),
  .result_valid_o(result_valid_o),
  .result_ready_i(result_ready_i),
  .result_o(result_o),
  .index_q(index_q),
  .commit_i(commit_i),
  .busy_o(busy_o)
);
