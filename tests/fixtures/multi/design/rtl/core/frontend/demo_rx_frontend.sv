// RX-only front-end: source selection, integer gearbox and CDC boundaries.
//
// TX can be backpressured. The ADC cannot; losing an ADC sample invalidates
// the complete acquisition until coordinated reset. Every CDC payload uses
// the qualified library FIFO, not independent bit synchronizers.
module demo_rx_frontend #(
  parameter int SampleWidth = 16,
  parameter int GearboxFactor = 2,
  parameter int TxFifoDepth = 16,
  parameter int AdcFifoDepth = 32
) (
  input logic clk_tx_i,
  input logic clk_adc_i,
  input logic clk_dsp_i,
  input logic rst_tx_ni,
  input logic rst_adc_ni,
  input logic rst_dsp_ni,

  // ADC-domain source control, immutable in one reset epoch.
  input logic enable_i,
  input logic loopback_i,

  // TX ready/valid and ADC valid-only interfaces.
  input  logic [2*SampleWidth-1:0] tx_data_i,
  input  logic tx_valid_i,
  output logic tx_ready_o,
  input  logic [2*SampleWidth-1:0] adc_data_i,
  input  logic adc_valid_i,

  // DSP-domain output stream.
  output logic [2*SampleWidth-1:0] dsp_data_o,
  output logic dsp_valid_o,
  input  logic dsp_ready_i,

  // Local telemetry. The sticky fault is synchronized to the DSP domain.
  output logic fault_adc_o,
  output logic fault_dsp_o,
  output logic [31:0] adc_count_o,
  output logic [31:0] tx_count_o,
  output logic [31:0] dropped_o,
  output logic [31:0] tx_depth_o,
  output logic [31:0] dsp_depth_o
);
  localparam int SampleBits = 2 * SampleWidth;
  logic tx_enable_adc, tx_enable, tx_fifo_ready, tx_rvalid, tx_rready;
  logic [SampleBits-1:0] tx_rdata, selected;
  logic source_valid, source_ready, word_valid, word_ready;
  logic [SampleBits*GearboxFactor-1:0] word_data, dsp_word;
  logic dsp_word_valid, dsp_word_ready;
  logic [$clog2(TxFifoDepth+1)-1:0] tx_depth;
  logic [$clog2(AdcFifoDepth+1)-1:0] dsp_depth;

  ///////////////////////
  // TX to ADC CDC     //
  ///////////////////////

  // Register the combined control in its launch domain before synchronization.
  // The added ADC cycle is part of the backpressure latency. An ADC fault
  // invalidates the entire acquisition; any in-flight TX word is discarded
  // by the coordinated reset before another acquisition starts.
  always_ff @(posedge clk_adc_i or negedge rst_adc_ni) begin
    if (!rst_adc_ni)
      tx_enable_adc <= 1'b0;
    else
      tx_enable_adc <= enable_i && loopback_i && !fault_adc_o;
  end

  // Synchronize only the registered single-bit enable; the FIFO owns payload CDC.
  prim_flop_2sync #(
    .Width(1)
  ) u_tx_enable (
    .clk_i (clk_tx_i),
    .rst_ni(rst_tx_ni),
    .d_i   (tx_enable_adc),
    .q_o   (tx_enable)
  );

  prim_fifo_async #(
    .Width(SampleBits),
    .Depth(TxFifoDepth)
  ) u_tx_fifo (
    .clk_wr_i(clk_tx_i),
    .rst_wr_ni(rst_tx_ni),
    .wvalid_i(tx_valid_i && tx_enable),
    .wready_o(tx_fifo_ready),
    .wdata_i (tx_data_i),
    .wdepth_o(),
    .clk_rd_i(clk_adc_i),
    .rst_rd_ni(rst_adc_ni),
    .rvalid_o(tx_rvalid),
    .rready_i(tx_rready),
    .rdata_o (tx_rdata),
    .rdepth_o(tx_depth)
  );
  assign tx_ready_o = tx_enable && tx_fifo_ready;

  //////////////////////////
  // ADC source selection //
  //////////////////////////

  assign selected = loopback_i ? tx_rdata : adc_data_i;
  assign source_valid = enable_i && !fault_adc_o && (loopback_i ? tx_rvalid : adc_valid_i);
  assign tx_rready = enable_i && !fault_adc_o && loopback_i && source_ready;

  demo_gearbox #(
    .SampleBits(SampleBits),
    .Factor(GearboxFactor)
  ) u_gearbox (
    .clk_i       (clk_adc_i),
    .rst_ni      (rst_adc_ni),
    .data_i      (selected),
    .valid_i     (source_valid),
    .ready_o     (source_ready),
    .word_o      (word_data),
    .word_valid_o(word_valid),
    .word_ready_i(word_ready)
  );

  //////////////////////
  // ADC to DSP CDC   //
  //////////////////////

  prim_fifo_async #(
    .Width(SampleBits * GearboxFactor),
    .Depth(AdcFifoDepth)
  ) u_dsp_fifo (
    .clk_wr_i(clk_adc_i),
    .rst_wr_ni(rst_adc_ni),
    .wvalid_i(word_valid),
    .wready_o(word_ready),
    .wdata_i (word_data),
    .wdepth_o(dsp_depth),
    .clk_rd_i(clk_dsp_i),
    .rst_rd_ni(rst_dsp_ni),
    .rvalid_o(dsp_word_valid),
    .rready_i(dsp_word_ready),
    .rdata_o (dsp_word),
    .rdepth_o()
  );

  demo_unpacker #(
    .SampleBits(SampleBits),
    .Factor(GearboxFactor)
  ) u_unpacker (
    .clk_i       (clk_dsp_i),
    .rst_ni      (rst_dsp_ni),
    .word_i      (dsp_word),
    .word_valid_i(dsp_word_valid),
    .word_ready_o(dsp_word_ready),
    .data_o      (dsp_data_o),
    .valid_o     (dsp_valid_o),
    .ready_i     (dsp_ready_i)
  );

  prim_flop_2sync #(
    .Width(1)
  ) u_loss_sync (
    .clk_i (clk_dsp_i),
    .rst_ni(rst_dsp_ni),
    .d_i   (fault_adc_o),
    .q_o   (fault_dsp_o)
  );

  ///////////////////////////
  // ADC telemetry and loss //
  ///////////////////////////

  assign tx_depth_o = 32'(tx_depth);
  assign dsp_depth_o = 32'(dsp_depth);

  // Count selected ADC presentations, accepted TX transfers, and every ADC
  // sample lost once overflow occurs. Counts wrap modulo 2**32.
  always_ff @(posedge clk_adc_i or negedge rst_adc_ni) begin
    if (!rst_adc_ni) begin
      fault_adc_o <= 1'b0;
      adc_count_o <= '0;
      tx_count_o  <= '0;
      dropped_o   <= '0;
    end else begin
      if (enable_i && !loopback_i && adc_valid_i) begin
        adc_count_o <= adc_count_o + 1'b1;
        if (fault_adc_o || !source_ready) begin
          fault_adc_o <= 1'b1;
          dropped_o   <= dropped_o + 1'b1;
        end
      end
      if (tx_rvalid && tx_rready) begin
        tx_count_o <= tx_count_o + 1'b1;
      end
    end
  end

endmodule : demo_rx_frontend
