// One outstanding bundled-data transfer using a toggle handshake. DataT must
// be a synthesizable packed data type.
// Both domains must be reset together before use. Independent reset during a
// transfer is unsupported. Hold the source data until acknowledgement and
// constrain the bundled-data crossing so it settles before the synchronized
// request. This digital protocol does not replace physical CDC analysis.
module fx_prim_cdc_2phase #(
  parameter type DataT = logic
) (
  input  logic src_clk_i,
  input  logic src_rst_ni,
  input  DataT src_data_i,
  input  logic src_valid_i,
  output logic src_ready_o,

  input  logic dst_clk_i,
  input  logic dst_rst_ni,
  output DataT dst_data_o,
  output logic dst_valid_o,
  input  logic dst_ready_i
);

  logic request_q, acknowledge_q;
  logic request_sync, acknowledge_sync;
  DataT source_data_q, destination_data_q;
  logic destination_valid_q;

  ///////////////////
  // Source domain //
  ///////////////////

  fx_prim_ff_2sync u_ack_sync (
    .clk_i (src_clk_i),
    .rst_ni(src_rst_ni),
    .d_i   (acknowledge_q),
    .q_o   (acknowledge_sync)
  );

  assign src_ready_o = src_rst_ni && (request_q == acknowledge_sync);

  always_ff @(posedge src_clk_i or negedge src_rst_ni) begin
    if (!src_rst_ni) begin
      request_q     <= 1'b0;
      source_data_q <= '0;
    end else if (src_valid_i && src_ready_o) begin
      request_q     <= ~request_q;
      source_data_q <= src_data_i;
    end
  end

  ////////////////////////
  // Destination domain //
  ////////////////////////

  fx_prim_ff_2sync u_req_sync (
    .clk_i (dst_clk_i),
    .rst_ni(dst_rst_ni),
    .d_i   (request_q),
    .q_o   (request_sync)
  );

  // Capture the stable bundle only after the request passes the synchronizer.
  // Keep data and valid stable throughout destination backpressure.
  always_ff @(posedge dst_clk_i or negedge dst_rst_ni) begin
    if (!dst_rst_ni) begin
      acknowledge_q       <= 1'b0;
      destination_valid_q <= 1'b0;
      destination_data_q  <= '0;
    end else if (destination_valid_q && dst_ready_i) begin
      acknowledge_q       <= request_sync;
      destination_valid_q <= 1'b0;
    end else if (!destination_valid_q && (request_sync != acknowledge_q)) begin
      destination_data_q  <= source_data_q;
      destination_valid_q <= 1'b1;
    end
  end

  assign dst_valid_o = dst_rst_ni && destination_valid_q;
  assign dst_data_o = destination_data_q;

endmodule
