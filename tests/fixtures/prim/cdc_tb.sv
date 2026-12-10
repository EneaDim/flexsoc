// Digital verification of the bundled-data toggle handshake across unrelated
// clocks, including backpressure and coordinated reset. No analog CDC claim.
module cdc_tb;
  logic src_clk = 1'b0;
  logic dst_clk = 1'b0;
  always #5 src_clk = !src_clk;
  always #7 dst_clk = !dst_clk;
  logic rst_n;
  logic [15:0] src_data, dst_data;
  logic src_valid, src_ready, dst_valid, dst_ready;
  typedef logic [15:0] data_t;

  fx_prim_cdc_2phase #(.DataT(data_t)) u_cdc (
    .src_clk_i  (src_clk),
    .src_rst_ni (rst_n),
    .src_data_i (src_data),
    .src_valid_i(src_valid),
    .src_ready_o(src_ready),
    .dst_clk_i  (dst_clk),
    .dst_rst_ni (rst_n),
    .dst_data_o (dst_data),
    .dst_valid_o(dst_valid),
    .dst_ready_i(dst_ready)
  );

  task automatic send(input data_t value);
    @(negedge src_clk);
    src_data = value;
    src_valid = 1'b1;
    do begin
      @(posedge src_clk);
    end while (!src_ready);
    @(negedge src_clk);
    src_valid = 1'b0;
    src_data = ~value;  // Payload must already be captured by the source.
  endtask

  task automatic receive(input data_t expected);
    @(negedge dst_clk);
    while (!dst_valid) @(negedge dst_clk);
    repeat (3) begin
      assert (dst_valid && dst_data == expected)
        else $fatal(1, "CDC payload changed during backpressure");
      @(negedge dst_clk);
    end
    dst_ready = 1'b1;
    @(posedge dst_clk);
    assert (dst_valid && dst_data == expected) else $fatal(1, "CDC transfer");
    @(negedge dst_clk);
    dst_ready = 1'b0;
  endtask

  initial begin
    rst_n = 1'b0;
    src_valid = 1'b0;
    src_data = '0;
    dst_ready = 1'b0;
    repeat (3) @(negedge src_clk);
    rst_n = 1'b1;
    fork
      begin : producer
        for (int unsigned i = 0; i < 20; i++) begin
          send(16'(i + 100));
        end
      end
      begin : consumer
        for (int unsigned i = 0; i < 20; i++) begin
          receive(16'(i + 100));
        end
      end
    join
    repeat (4) @(negedge src_clk);
    assert (src_ready && !dst_valid) else $fatal(1, "CDC phantom transfer");
    send(16'h1234);
    @(negedge dst_clk);
    while (!dst_valid) @(negedge dst_clk);
    rst_n = 1'b0;
    repeat (3) @(negedge src_clk);
    rst_n = 1'b1;
    repeat (4) @(negedge dst_clk);
    assert (!dst_valid && src_ready) else $fatal(1, "CDC reset did not discard transfer");
    send(16'hbeef);
    receive(16'hbeef);
    $display("PRIMITIVE_CDC_PASS");
    $finish;
  end

  initial begin
    #100000;
    $fatal(1, "CDC test timed out");
  end
endmodule
