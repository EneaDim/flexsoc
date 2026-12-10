// Explicit FPV binding for demo_unpacker; connections are in the target scope.

bind demo_unpacker demo_unpacker_assert_fpv #(
  .SampleBits(SampleBits),
  .Factor(Factor)
) u_demo_unpacker_assert_fpv (
  .clk_i(clk_i),
  .rst_ni(rst_ni),
  .lane_q(lane_q),
  .valid_o(valid_o),
  .ready_i(ready_i),
  .data_o(data_o)
);
