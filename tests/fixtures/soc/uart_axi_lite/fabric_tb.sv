// Directed checking testbench for the generated, native PULP AXI4-Lite fabric.
module fabric_tb;
  import axi_lite_main_pkg::*;
  logic clk_i = 0;
  logic rst_ni = 0;
  always #5 clk_i = ~clk_i;
  axi_lite_req_t [1:0] host_req;
  axi_lite_rsp_t [1:0] host_rsp;
  axi_lite_req_t [1:0] dev_req;
  axi_lite_rsp_t [1:0] dev_rsp;
  int writes [2];
  int reads [2];

  xbar_main dut (
    .clk_i, .rst_ni,
    .axi_uart_host_i(host_req[0]), .axi_uart_host_o(host_rsp[0]),
    .axi_second_i(host_req[1]), .axi_second_o(host_rsp[1]),
    .axi_gpio_o(dev_req[0]), .axi_gpio_i(dev_rsp[0]),
    .axi_timer_o(dev_req[1]), .axi_timer_i(dev_rsp[1])
  );
  for (genvar d = 0; d < 2; d++) begin : gen_device
    fabric_test_device u_device (.clk_i, .rst_ni, .req_i(dev_req[d]), .rsp_o(dev_rsp[d]),
                                .writes_o(writes[d]), .reads_o(reads[d]));
  end

  task automatic write_request(input int host, input addr_t addr, input data_t data,
                               input strb_t strb, input bit data_first,
                               input axi_pkg::resp_t expected);
    // Assert the two channels at different times. Neither may wait for the other
    // channel's READY before it asserts VALID (W-first may stall inside a demux).
    fork
      begin
        repeat (data_first ? 4 : 1) @(negedge clk_i);
        host_req[host].aw = '{addr: addr, prot: '0};
        host_req[host].aw_valid = 1;
        do @(posedge clk_i); while (!host_rsp[host].aw_ready);
        @(negedge clk_i);
        host_req[host].aw_valid = 0;
      end
      begin
        repeat (data_first ? 1 : 4) @(negedge clk_i);
        host_req[host].w = '{data: data, strb: strb};
        host_req[host].w_valid = 1;
        do @(posedge clk_i); while (!host_rsp[host].w_ready);
        @(negedge clk_i);
        host_req[host].w_valid = 0;
      end
    join
    // BREADY is intentionally low. The response must remain stable.
    do @(posedge clk_i); while (!host_rsp[host].b_valid);
    repeat (4) begin
      @(posedge clk_i);
      if (!host_rsp[host].b_valid || host_rsp[host].b.resp !== expected)
        $fatal(1, "Write response lost, misrouted or changed under backpressure");
    end
    @(negedge clk_i);
    host_req[host].b_ready = 1;
    @(posedge clk_i);
    @(negedge clk_i);
    host_req[host].b_ready = 0;
  endtask

  task automatic read_request(input int host, input addr_t addr, input data_t expected_data,
                              input axi_pkg::resp_t expected);
    data_t received;
    @(negedge clk_i);
    host_req[host].ar = '{addr: addr, prot: '0};
    host_req[host].ar_valid = 1;
    do @(posedge clk_i); while (!host_rsp[host].ar_ready);
    @(negedge clk_i);
    host_req[host].ar_valid = 0;
    do @(posedge clk_i); while (!host_rsp[host].r_valid);
    received = host_rsp[host].r.data;
    repeat (4) begin
      @(posedge clk_i);
      if (!host_rsp[host].r_valid || host_rsp[host].r.resp !== expected ||
          host_rsp[host].r.data !== received ||
          received !== expected_data)
        $fatal(1, "Read response lost, misrouted or changed under backpressure");
    end
    @(negedge clk_i);
    host_req[host].r_ready = 1;
    @(posedge clk_i);
    @(negedge clk_i);
    host_req[host].r_ready = 0;
  endtask

  initial begin
    host_req = '0;
    repeat (3) @(negedge clk_i);
    rst_ni = 1;
    // Independent AW and W arrival and simultaneous contention at GPIO.
    fork
      write_request(0, 32'h80000000, 32'h11223344, 4'hf, 0, axi_pkg::RESP_OKAY);
      write_request(1, 32'h80000004, 32'h55667788, 4'h5, 1, axi_pkg::RESP_OKAY);
    join
    fork
      read_request(0, 32'h80000000, 32'h11223344, axi_pkg::RESP_OKAY);
      read_request(1, 32'h80000004, 32'h00660088, axi_pkg::RESP_OKAY);
    join
    // Both hosts may reach both devices; check the exclusive 2**32 upper bound.
    write_request(1, 32'hfffffffc, 32'hcafebabe, 4'hf, 1, axi_pkg::RESP_OKAY);
    read_request(0, 32'hfffffffc, 32'hcafebabe, axi_pkg::RESP_OKAY);
    // Native PULP error data is preserved inside the fabric.
    read_request(1, 32'h80000010, 32'hbadcab1e, axi_pkg::RESP_DECERR);
    write_request(0, 32'h80000010, 32'hdeadbeef, 4'hf, 0, axi_pkg::RESP_DECERR);
    if (writes[0] != 2 || reads[0] != 2 || writes[1] != 1 || reads[1] != 1)
      $fatal(1, "Lost, duplicated or misdecoded transaction");
    // Leave a response unconsumed and reset every participant, including cuts.
    @(negedge clk_i);
    host_req[0].ar = '{addr: 32'h80000000, prot: '0};
    host_req[0].ar_valid = 1;
    do @(posedge clk_i); while (!host_rsp[0].ar_ready);
    @(negedge clk_i);
    host_req[0].ar_valid = 0;
    do @(posedge clk_i); while (!host_rsp[0].r_valid);
    @(negedge clk_i);
    rst_ni = 0;
    host_req = '0;
    repeat (3) @(negedge clk_i);
    rst_ni = 1;
    repeat (8) @(posedge clk_i);
    if (host_rsp[0].r_valid || host_rsp[0].b_valid || host_rsp[1].r_valid || host_rsp[1].b_valid)
      $fatal(1, "Aborted response replayed after reset");
    write_request(0, 32'h80000008, 32'h12345678, 4'hf, 1, axi_pkg::RESP_OKAY);
    read_request(1, 32'h80000008, 32'h12345678, axi_pkg::RESP_OKAY);
    if (writes[0] != 1 || reads[0] != 1 || writes[1] || reads[1])
      $fatal(1, "Reset recovery lost or duplicated a transaction");
    $display("AXI_LITE_FABRIC_PASS");
    $finish;
  end
  initial begin
    #20000;
    $fatal(1, "Timeout waiting for AXI4-Lite fabric completion");
  end
endmodule

// A deliberately simple independently handshaken device, not part of generated RTL.
module fabric_test_device (
  input logic clk_i, rst_ni,
  input axi_lite_main_pkg::axi_lite_req_t req_i,
  output axi_lite_main_pkg::axi_lite_rsp_t rsp_o,
  output int writes_o, reads_o
);
  import axi_lite_main_pkg::*;
  logic aw_pending_q, w_pending_q, b_valid_q, r_valid_q;
  addr_t aw_addr_q;
  axi_lite_w_chan_t w_q;
  data_t memory_q [8];
  data_t rdata_q;
  assign rsp_o = '{aw_ready: !aw_pending_q && !b_valid_q,
                   w_ready: !w_pending_q && !b_valid_q,
                   b: '{resp: axi_pkg::RESP_OKAY}, b_valid: b_valid_q,
                   ar_ready: !r_valid_q,
                   r: '{data: rdata_q, resp: axi_pkg::RESP_OKAY}, r_valid: r_valid_q};
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      aw_pending_q <= 0;
      w_pending_q <= 0;
      b_valid_q <= 0;
      r_valid_q <= 0;
      aw_addr_q <= '0;
      w_q <= '0;
      rdata_q <= '0;
      writes_o <= 0;
      reads_o <= 0;
      for (int i = 0; i < 8; i++) memory_q[i] <= '0;
    end else begin
      if (req_i.aw_valid && rsp_o.aw_ready) begin
        aw_addr_q <= req_i.aw.addr;
        aw_pending_q <= 1;
      end
      if (req_i.w_valid && rsp_o.w_ready) begin
        w_q <= req_i.w;
        w_pending_q <= 1;
      end
      if (aw_pending_q && w_pending_q && !b_valid_q) begin
        for (int byte_idx = 0; byte_idx < 4; byte_idx++)
          if (w_q.strb[byte_idx]) memory_q[aw_addr_q[4:2]][8*byte_idx+:8] <= w_q.data[8*byte_idx+:8];
        aw_pending_q <= 0;
        w_pending_q <= 0;
        b_valid_q <= 1;
        writes_o <= writes_o + 1;
      end
      if (b_valid_q && req_i.b_ready) b_valid_q <= 0;
      if (req_i.ar_valid && rsp_o.ar_ready) begin
        rdata_q <= memory_q[req_i.ar.addr[4:2]];
        r_valid_q <= 1;
        reads_o <= reads_o + 1;
      end
      if (r_valid_q && req_i.r_ready) r_valid_q <= 0;
    end
  end
endmodule
