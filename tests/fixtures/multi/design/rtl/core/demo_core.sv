// Complex RX front-end with ADC- and DSP-local register banks.
//
// TX is an external ready/valid loopback source, not a local transmitter.
// Configuration and source selection are immutable for one coordinated
// reset epoch. No software-visible multi-bit status crosses a clock boundary.
module demo_core
  import demo_adc_reg_pkg::*;
  import demo_dsp_reg_pkg::*;
#(
  parameter int GearboxFactor = 2,
  parameter int TxFifoDepth = 16,
  parameter int AdcFifoDepth = 32,
  parameter int SamplesPerSymbol = 4
) (
  input logic clk_tx_i,
  input logic clk_adc_i,
  input logic clk_dsp_i,
  input logic rst_tx_ni,
  input logic rst_adc_ni,
  input logic rst_dsp_ni,

  // Independent register banks in their respective local clock domains.
  input  demo_adc_reg2hw_t adc_reg2hw_i,
  output demo_adc_hw2reg_t adc_hw2reg_o,
  input  demo_dsp_reg2hw_t dsp_reg2hw_i,
  output demo_dsp_hw2reg_t dsp_hw2reg_o,

  // ADC valid-only stream, one complex sample per asserted valid.
  input logic signed [15:0] adc_i_i,
  input logic signed [15:0] adc_q_i,
  input logic adc_valid_i,

  // External TX loopback, with backpressure.
  input  logic signed [15:0] tx_i_i,
  input  logic signed [15:0] tx_q_i,
  input  logic tx_valid_i,
  output logic tx_ready_o,

  // Recovered complex symbols (DSP domain).
  output logic signed [15:0] symbol_i_o,
  output logic signed [15:0] symbol_q_o,
  output logic symbol_valid_o,
  input  logic symbol_ready_i
);
  import demo_fixed_pkg::wide_t;

  logic adc_configured_q, adc_enable_q, loopback_q, adc_error_q;
  logic adc_commit, fault_adc, fault_dsp;
  logic [31:0] adc_count, tx_count, dropped, tx_depth, dsp_depth;
  logic [31:0] dsp_data;
  logic dsp_valid, dsp_ready;
  logic dsp_commit_req, snapshot_req, dsp_commit, dsp_configured_q, dsp_error_q;
  logic [31:0] symbols, symbols_q;
  wide_t error, integral, position, error_q, integral_q;
  logic [19:0] phase_q;
  wide_t freq_init, integral_limit, step_limit;

  ////////////////////////
  // ADC configuration  //
  ////////////////////////

  // A second source commit is deliberately rejected. Changing a live mux
  // would otherwise mix sources in a partial gearbox word or in a FIFO.
  assign adc_commit = adc_reg2hw_i.command.qe && adc_reg2hw_i.command.q;
  always_ff @(posedge clk_adc_i or negedge rst_adc_ni) begin
    if (!rst_adc_ni) begin
      adc_configured_q <= 1'b0;
      adc_enable_q     <= 1'b0;
      loopback_q       <= 1'b0;
      adc_error_q      <= 1'b0;
    end else if (adc_commit) begin
      if (adc_configured_q) begin
        adc_error_q <= 1'b1;
      end else begin
        adc_configured_q <= 1'b1;
        adc_enable_q     <= adc_reg2hw_i.ctrl.en.q;
        loopback_q       <= adc_reg2hw_i.ctrl.loopback.q;
      end
    end
  end

  ////////////////////////
  // RX source and CDC  //
  ////////////////////////

  demo_rx_frontend #(
    .GearboxFactor(GearboxFactor),
    .TxFifoDepth  (TxFifoDepth),
    .AdcFifoDepth (AdcFifoDepth)
  ) u_frontend (
    .clk_tx_i,
    .clk_adc_i,
    .clk_dsp_i,
    .rst_tx_ni,
    .rst_adc_ni,
    .rst_dsp_ni,

    .enable_i  (adc_enable_q),
    .loopback_i(loopback_q),

    .tx_data_i({tx_i_i, tx_q_i}),
    .tx_valid_i,
    .tx_ready_o,
    .adc_data_i({adc_i_i, adc_q_i}),
    .adc_valid_i,

    .dsp_data_o (dsp_data),
    .dsp_valid_o(dsp_valid),
    .dsp_ready_i(dsp_ready),

    .fault_adc_o(fault_adc),
    .fault_dsp_o(fault_dsp),
    .adc_count_o(adc_count),
    .tx_count_o (tx_count),
    .dropped_o  (dropped),
    .tx_depth_o (tx_depth),
    .dsp_depth_o(dsp_depth)
  );

  ///////////////////////////////
  // DSP configuration / status //
  ///////////////////////////////

  // All loop gains and limits must be validated before the first sample.
  // Bound the symbol step so that at most one scheduled point can occur per
  // input interval. Snapshot is an atomic local DSP-clock operation.
  assign dsp_commit_req = dsp_reg2hw_i.command.commit.qe && dsp_reg2hw_i.command.commit.q;
  assign snapshot_req = dsp_reg2hw_i.command.snapshot.qe && dsp_reg2hw_i.command.snapshot.q;
  assign freq_init = wide_t'($signed(dsp_reg2hw_i.freq_init.q));
  assign integral_limit = wide_t'({1'b0, dsp_reg2hw_i.integral_limit.q});
  assign step_limit = wide_t'({1'b0, dsp_reg2hw_i.step_limit.q});
  assign dsp_commit = dsp_commit_req && !snapshot_req && !dsp_configured_q && !fault_dsp &&
      (dsp_reg2hw_i.loop_gain.kp_shift.q <= 5'd20) &&
      (dsp_reg2hw_i.loop_gain.ki_shift.q <= 5'd20) &&
      (integral_limit <= step_limit) &&
      (step_limit < ((wide_t'(SamplesPerSymbol) - 2) <<< 20)) &&
      (freq_init >= -integral_limit) && (freq_init <= integral_limit);

  always_ff @(posedge clk_dsp_i or negedge rst_dsp_ni) begin
    if (!rst_dsp_ni) begin
      dsp_configured_q <= 1'b0;
      dsp_error_q      <= 1'b0;
      symbols_q        <= '0;
      error_q          <= '0;
      integral_q       <= '0;
      phase_q          <= '0;
    end else begin
      if (dsp_commit) begin
        dsp_configured_q <= 1'b1;
        dsp_error_q      <= 1'b0;
      end else if (dsp_commit_req) begin
        dsp_error_q <= 1'b1;
      end
      if (snapshot_req && !dsp_commit_req) begin
        symbols_q  <= symbols;
        error_q    <= error;
        integral_q <= integral;
        phase_q    <= position[19:0];
      end
    end
  end

  ///////////////////////
  // DSP timing core   //
  ///////////////////////

  demo_timing_recovery #(
    .SamplesPerSymbol(SamplesPerSymbol)
  ) u_timing (
    .clk_i(clk_dsp_i),
    .rst_ni(rst_dsp_ni),

    .commit_i        (dsp_commit),
    .configured_i    (dsp_configured_q),
    .fault_i         (fault_dsp),
    .enable_i        (dsp_reg2hw_i.recovery_ctrl.q),
    .kp_shift_i      (dsp_reg2hw_i.loop_gain.kp_shift.q),
    .ki_shift_i      (dsp_reg2hw_i.loop_gain.ki_shift.q),
    .phase_i         (dsp_reg2hw_i.phase_init.q),
    .frequency_i     (dsp_reg2hw_i.freq_init.q),
    .integral_limit_i(dsp_reg2hw_i.integral_limit.q),
    .step_limit_i    (dsp_reg2hw_i.step_limit.q),

    .i_i    ($signed(dsp_data[31:16])),
    .q_i    ($signed(dsp_data[15:0])),
    .valid_i(dsp_valid),
    .ready_o(dsp_ready),
    .i_o    (symbol_i_o),
    .q_o    (symbol_q_o),
    .valid_o(symbol_valid_o),
    .ready_i(symbol_ready_i),

    .symbols_o (symbols),
    .error_o   (error),
    .integral_o(integral),
    .position_o(position)
  );

  ////////////////////////
  // Local CSR readback //
  ////////////////////////

  // ADC status and counters are live, and DSP telemetry is snapshotted.
  always_comb begin
    adc_hw2reg_o = '0;
    adc_hw2reg_o.status.configured.d = adc_configured_q;
    adc_hw2reg_o.status.overflow.d   = fault_adc;
    adc_hw2reg_o.status.error.d      = adc_error_q;
    adc_hw2reg_o.adc_sample_count.d  = adc_count;
    adc_hw2reg_o.tx_sample_count.d   = tx_count;
    adc_hw2reg_o.dropped_samples.d   = dropped;
    adc_hw2reg_o.tx_fifo_depth.d     = tx_depth;
    adc_hw2reg_o.dsp_fifo_depth.d    = dsp_depth;

    dsp_hw2reg_o = '0;
    dsp_hw2reg_o.status.configured.d = dsp_configured_q;
    dsp_hw2reg_o.status.fault.d      = fault_dsp;
    dsp_hw2reg_o.status.error.d      = dsp_error_q;
    dsp_hw2reg_o.ted_error_lo.d      = error_q[31:0];
    dsp_hw2reg_o.ted_error_hi.d      = error_q[63:32];
    dsp_hw2reg_o.phase_est.d         = phase_q;
    dsp_hw2reg_o.freq_est.d          = integral_q[31:0];
    dsp_hw2reg_o.symbol_count.d      = symbols_q;
  end

  // Reject unsupported gearbox factors, asynchronous FIFO depths and SPS.
  initial begin
    if (!(GearboxFactor >= 1 && GearboxFactor <= 4)) begin
      $fatal(1, "GearboxFactor must be 1..4");
    end
    if (!(TxFifoDepth >= 2 && (TxFifoDepth & (TxFifoDepth - 1)) == 0)) begin
      $fatal(1, "TX FIFO depth must be power of two");
    end
    if (!(AdcFifoDepth >= 2 && (AdcFifoDepth & (AdcFifoDepth - 1)) == 0)) begin
      $fatal(1, "ADC FIFO depth must be power of two");
    end
    if (!(SamplesPerSymbol >= 3 && SamplesPerSymbol <= 16)) begin
      $fatal(1, "SamplesPerSymbol must be 3..16");
    end
  end
endmodule : demo_core
