// Blind constant-modulus equalizer (one accepted sample in flight).
//
// The folded scheduler uses one signed 18 x 32 multiplier for the FIR,
// input power, output energy, CMA error and per-tap gradient. The tap array
// changes only within the adaptation phase. The next sample cannot observe a
// partially updated vector. See spec/tds.md for the fixed-point contract.
module demo_equalizer_datapath #(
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
  output logic signed [15:0] result_o,

  // Live telemetry; the CSR boundary snapshots it while idle.
  input logic busy_i, sample_fire_i,
  input logic fir_i, power_i, energy_i, error_i, gradient_i,
  output logic enabled_o, adapt_ready_o, last_tap_o,
  output int unsigned index_o,
  output logic signed [17:0] taps_o[8],
  output logic [31:0] samples_o,
  output logic [31:0] updates_o,
  output logic [31:0] clips_o
);
  import demo_fixed_pkg::wide_t;
  import demo_fixed_pkg::rne_right;
  import demo_fixed_pkg::sat;

  // The legal tap count is 1..8. Keep the tap selector as narrow as the
  // elaborated array, while retaining the full-width FPV observation port.
  localparam int IndexWidth = (NumTaps > 1) ? $clog2(NumTaps) : 1;
  typedef logic [IndexWidth-1:0] tap_index_t;
  tap_index_t index_q;
  logic enable_q, adapt_q;
  logic [3:0] step_q, loop_q, power_shift_q;
  logic [31:0] target_q, threshold_q;
  logic signed [15:0] delay_q[NumTaps];
  logic signed [17:0] tap_q[NumTaps];
  logic signed [39:0] gradient_q[NumTaps];
  // Prefetch the selected tap operands alongside the index update. The
  // arithmetic stage no longer traverses the array read muxes in the same cycle.
  logic signed [15:0] selected_delay_q;
  logic signed [17:0] selected_tap_q;
  logic signed [39:0] selected_gradient_q;
  tap_index_t next_index;
  logic signed [39:0] acc_q;
  logic signed [31:0] power_q, energy_q;
  logic signed [16:0] error_q;
  logic signed [17:0] mul_a;
  logic signed [31:0] mul_b;
  logic signed [49:0] product;
  wide_t mul, acc_next, power_next, gradient_next, candidate, rounded;
  logic signed [15:0] result_d;
  assign enabled_o = enable_q;
  assign adapt_ready_o = adapt_q && power_next >= wide_t'({1'b0, threshold_q});
  assign last_tap_o = index_q == tap_index_t'(NumTaps - 1);
  assign index_o = 32'(index_q);
  assign next_index = last_tap_o ? '0 : index_q + 1'b1;

  // A new sample shifts the delay line at this same edge; use the incoming
  // sample for tap zero instead of the old delay_q[0]. At the final FIR tap,
  // prefetch tap zero for the upcoming gradient pass. During that pass each
  // next tap is read before it is modified. No extra controller cycles.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      selected_delay_q <= '0;
      selected_tap_q <= 18'sd65536;
      selected_gradient_q <= '0;
    end else if (commit_i && !busy_i) begin
      selected_delay_q <= '0;
      selected_tap_q <= taps_i[0];
      selected_gradient_q <= '0;
    end else if (sample_fire_i) begin
      selected_delay_q <= sample_i;
      selected_tap_q <= tap_q[0];
      selected_gradient_q <= gradient_q[0];
    end else if (fir_i || (gradient_i && !last_tap_o)) begin
      selected_delay_q <= delay_q[next_index];
      selected_tap_q <= tap_q[next_index];
      selected_gradient_q <= gradient_q[next_index];
    end
  end

  ///////////////////////
  // Shared multiplier //
  ///////////////////////

  // The target-energy difference is the widest multiplicand (32 bits).
  // All other multiplicands on port A fit in 18 bits. No second multiplier.
  always_comb begin
    mul_a = '0;
    mul_b = '0;
    unique case (1'b1)
      fir_i: begin
        mul_a = 18'(selected_tap_q);
        mul_b = 32'(selected_delay_q);
      end
      power_i: begin
        mul_a = 18'(delay_q[0]);
        mul_b = 32'(delay_q[0]);
      end
      energy_i: begin
        mul_a = 18'(result_o);
        mul_b = 32'(result_o);
      end
      error_i: begin
        mul_a = 18'(result_o);
        mul_b = 32'(wide_t'({1'b0, target_q}) - wide_t'(energy_q));
      end
      gradient_i: begin
        mul_a = 18'(error_q);
        mul_b = 32'(selected_delay_q);
      end
      default: begin
      end
    endcase
  end

  assign product = mul_a * mul_b;
  assign mul = wide_t'(product);

  ///////////////////////////////
  // Fixed-point next values   //
  ///////////////////////////////

  // FIR products have 31 fractional bits; quantization removes 16 bits.
  assign acc_next = wide_t'(acc_q) + mul;
  assign rounded = rne_right(acc_next, 6'd16);

  // Input power and gradient states both use 30 fractional bits. The two
  // IIR gains are powers of two, so no additional multipliers are needed.
  assign power_next = wide_t'(power_q) + rne_right(mul - wide_t'(power_q), {2'b0, power_shift_q});
  assign gradient_next = wide_t'(selected_gradient_q) +
                         rne_right(mul - wide_t'(selected_gradient_q), {2'b0, loop_q});
  assign candidate = wide_t'(selected_tap_q) + rne_right(gradient_next, 6'd14 + {2'b0, step_q});

  //////////////////
  // Output stage //
  //////////////////

  assign result_d = commit_i ? 16'sd0 :
                    ((fir_i && last_tap_o) ? 16'(sat(rounded, 16)) : result_o);
  fx_prim_ff #(
    .Width(16)
  ) u_result (
    .clk_i,
    .rst_ni,
    .d_i(result_d),
    .q_o(result_o)
  );

  ////////////////////////
  // Configuration state //
  ////////////////////////

  // Commit starts a new algorithm epoch. The delay line and loop states are
  // reset together with the active configuration and coefficient vector.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      enable_q      <= 1'b0;
      adapt_q       <= 1'b1;
      step_q        <= 4'd3;
      loop_q        <= 4'd2;
      power_shift_q <= 4'd4;
      target_q      <= 32'd268435456;
      threshold_q   <= 32'd1048576;
    end else if (commit_i && !busy_i) begin
      enable_q      <= enable_i;
      adapt_q       <= adapt_i;
      step_q        <= step_shift_i;
      loop_q        <= loop_shift_i;
      power_shift_q <= power_shift_i;
      target_q      <= target_i;
      threshold_q   <= threshold_i;
    end
  end

  /////////////////////
  // Datapath state  //
  /////////////////////

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      index_q   <= '0;
      acc_q     <= '0;
      power_q   <= '0;
      energy_q  <= '0;
      error_q   <= '0;
      samples_o <= '0;
      updates_o <= '0;
      clips_o   <= '0;
      for (int k = 0; k < NumTaps; k++) begin
        delay_q[k]    <= '0;
        gradient_q[k] <= '0;
        tap_q[k]      <= (k == 0) ? 18'sd65536 : 18'sd0;
      end
    end else if (commit_i && !busy_i) begin
      index_q   <= '0;
      acc_q     <= '0;
      power_q   <= '0;
      energy_q  <= '0;
      error_q   <= '0;
      samples_o <= '0;
      updates_o <= '0;
      clips_o   <= '0;
      for (int k = 0; k < NumTaps; k++) begin
        delay_q[k]    <= '0;
        gradient_q[k] <= '0;
        tap_q[k]      <= taps_i[k];
      end
    end else begin
      unique case (1'b1)
        sample_fire_i: begin
          // Newest sample is tap zero; shift only on an accepted sample.
          for (int k = NumTaps - 1; k > 0; k--) begin
            delay_q[k] <= delay_q[k-1];
          end
          delay_q[0] <= sample_i;
          samples_o  <= samples_o + 1'b1;
          acc_q      <= '0;
          index_q    <= '0;
        end
        fir_i: begin
          acc_q <= 40'(acc_next);
          if (last_tap_o) begin
            if (rounded != sat(rounded, 16)) begin
              clips_o <= clips_o + 1'b1;
            end
            index_q <= '0;
          end else begin
            index_q <= index_q + 1'b1;
          end
        end
        power_i:  power_q <= 32'(power_next);
        energy_i: energy_q <= 32'(mul);
        error_i:  error_q <= 17'(rne_right(mul, 6'd30));
        gradient_i: begin
          // A complete pass updates every tap before returning to Idle.
          gradient_q[index_q] <= 40'(gradient_next);
          tap_q[index_q]      <= 18'(sat(candidate, 18));
          if (candidate != sat(candidate, 18)) begin
            clips_o <= clips_o + 1'b1;
          end
          if (last_tap_o) begin
            updates_o <= updates_o + 1'b1;
            index_q   <= '0;
          end else begin
            index_q <= index_q + 1'b1;
          end
        end
        default: begin
          // Output and invalid-state recovery must not change the datapath.
        end
      endcase
    end
  end

  ////////////////////
  // Tap readback   //
  ////////////////////

  // The software-visible map has eight slots even for a smaller elaboration.
  for (genvar k = 0; k < 8; k++) begin : gen_readback
    if (k < NumTaps) begin : gen_active
      assign taps_o[k] = tap_q[k];
    end else begin : gen_unused
      assign taps_o[k] = '0;
    end
  end

endmodule : demo_equalizer_datapath
