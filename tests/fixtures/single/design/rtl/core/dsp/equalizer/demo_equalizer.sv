// Adaptive FIR equalizer with optional CMA adaptation (one sample in flight).
//
// The folded scheduler uses one signed 18 x 32 multiplier for the FIR,
// input power, output energy, CMA error and per-tap gradient. The tap array
// changes only within the adaptation phase. The next sample cannot observe a
// partially updated vector. See spec/tds.md for the fixed-point contract.
module demo_equalizer #(
  parameter int NumTaps = 8
) (
  input logic clk_i,
  input logic rst_ni,

  // Idle-only configuration commit; the CSR boundary validates the values.
  input logic commit_i,
  input logic enable_i,
  input logic adapt_i,
  input logic [3:0] step_shift_i,
  input logic [3:0] loop_shift_i,
  input logic [3:0] power_shift_i,
  input logic [31:0] target_i,
  input logic [31:0] threshold_i,
  input logic signed [17:0] taps_i[8],

  // S(16,15) sample and result streams.
  input  logic signed [15:0] sample_i,
  input  logic sample_valid_i,
  output logic sample_ready_o,
  output logic signed [15:0] result_o,
  output logic result_valid_o,
  input  logic result_ready_i,

  // Live telemetry; the CSR boundary snapshots it while idle.
  output logic busy_o,
  output logic signed [17:0] taps_o[8],
  output logic [31:0] samples_o,
  output logic [31:0] updates_o,
  output logic [31:0] clips_o
);
  logic enabled, adapt_ready, last_tap, sample_fire;
  logic fir, power, energy, error_phase, gradient;
  // Keep the tap-index observation in the convergence scope for FPV.
  int unsigned index_q;

  demo_equalizer_controller u_controller (
    .clk_i, .rst_ni, .commit_i,
    .enable_i(enabled), .adapt_ready_i(adapt_ready), .last_tap_i(last_tap),
    .sample_valid_i, .result_ready_i, .busy_o, .sample_ready_o, .result_valid_o,
    .sample_fire_o(sample_fire), .fir_o(fir), .power_o(power), .energy_o(energy),
    .error_o(error_phase), .gradient_o(gradient)
  );

  demo_equalizer_datapath #(.NumTaps(NumTaps)) u_datapath (
    .clk_i, .rst_ni, .commit_i, .enable_i, .adapt_i, .step_shift_i, .loop_shift_i,
    .power_shift_i, .target_i, .threshold_i, .taps_i, .sample_i, .result_o,
    .busy_i(busy_o), .sample_fire_i(sample_fire), .fir_i(fir), .power_i(power),
    .energy_i(energy), .error_i(error_phase), .gradient_i(gradient),
    .enabled_o(enabled), .adapt_ready_o(adapt_ready), .last_tap_o(last_tap),
    .index_o(index_q), .taps_o, .samples_o, .updates_o, .clips_o
  );
endmodule : demo_equalizer
