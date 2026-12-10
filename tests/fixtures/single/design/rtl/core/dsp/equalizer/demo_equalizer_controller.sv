// Folded equalizer transaction scheduler. Datapath owns arithmetic and tap index.
module demo_equalizer_controller (
  input logic clk_i, rst_ni,
  input logic commit_i, enable_i, adapt_ready_i, last_tap_i,
  input logic sample_valid_i, result_ready_i,
  output logic busy_o, sample_ready_o, result_valid_o, sample_fire_o,
  output logic fir_o, power_o, energy_o, error_o, gradient_o
);
  typedef enum logic [2:0] {
    Idle,
    Fir,
    Power,
    Energy,
    Error,
    Gradient,
    Output
  } state_e;

  state_e state_d, state_q;
  assign busy_o = state_q != Idle;
  assign sample_ready_o = !busy_o && enable_i && !commit_i;
  assign sample_fire_o = sample_valid_i && sample_ready_o;
  assign result_valid_o = state_q == Output;

  always_comb begin
    state_d = state_q;
    if (commit_i && !busy_o) begin
      state_d = Idle;
    end else begin
      unique case (state_q)
        Idle:     if (sample_fire_o) state_d = Fir;
        Fir:      if (last_tap_i) state_d = Power;
        Power:    state_d = adapt_ready_i ?
                            Energy : Output;
        Energy:   state_d = Error;
        Error:    state_d = Gradient;
        Gradient: if (last_tap_i) state_d = Output;
        Output:   if (result_ready_i) state_d = Idle;
        default:  state_d = Idle;
      endcase
    end
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      state_q <= Idle;
    end else begin
      state_q <= state_d;
    end
  end

  assign fir_o = state_q == Fir;
  assign power_o = state_q == Power;
  assign energy_o = state_q == Energy;
  assign error_o = state_q == Error;
  assign gradient_o = state_q == Gradient;
endmodule : demo_equalizer_controller
