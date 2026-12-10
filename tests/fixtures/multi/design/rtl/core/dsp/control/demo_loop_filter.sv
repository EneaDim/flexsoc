// Gardner PI loop: Q30 error to bounded Q20 integral and position correction.
// This block is purely combinational; the timing controller owns commit and
// symbol-event enables so that a stalled sample cannot advance the loop.
module demo_loop_filter (
  input  logic enable_i,
  input  logic [4:0] kp_shift_i,
  input  logic [4:0] ki_shift_i,
  input  logic signed [63:0] error_i,
  input  logic signed [63:0] integral_i,
  input  logic signed [63:0] integral_limit_i,
  input  logic signed [63:0] step_limit_i,
  output logic signed [63:0] integral_o,
  output logic signed [63:0] correction_o
);
  import demo_fixed_pkg::wide_t;
  import demo_fixed_pkg::rne;

  function automatic wide_t clip(input wide_t value, input wide_t limit);
    return (value < -limit) ? -limit : ((value > limit) ? limit : value);
  endfunction

  // Ten bits convert the TED's Q30 representation to Q20 before the gain.
  assign integral_o = enable_i ?
      clip(integral_i + rne(error_i, 10 + int'(ki_shift_i)), integral_limit_i) : integral_i;
  assign correction_o = enable_i ?
      clip(integral_o + rne(error_i, 10 + int'(kp_shift_i)), step_limit_i) : 64'sd0;
endmodule : demo_loop_filter
