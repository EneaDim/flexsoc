// Exercise the real generated RegIface fabric with independent host stimuli.
module fabric_tb;
  import reg_main_pkg::*;
  logic clk_i = 0;
  logic rst_ni = 0;
  always #5 clk_i = ~clk_i;
  reg_req_t a_req, b_req, gpio_req, timer_req;
  reg_rsp_t a_rsp, b_rsp, gpio_rsp, timer_rsp;
  logic gpio_ready = 0;
  int gpio_count = 0;
  int timer_count = 0;
  reg_req_t stalled_req;
  logic stalled = 0;

  xbar_main dut (
    .clk_i, .rst_ni,
    .reg_uart_host_i(a_req), .reg_uart_host_o(a_rsp),
    .reg_second_i(b_req), .reg_second_o(b_rsp),
    .reg_gpio_o(gpio_req), .reg_gpio_i(gpio_rsp),
    .reg_timer_o(timer_req), .reg_timer_i(timer_rsp)
  );
  assign gpio_rsp = '{ready: gpio_ready & gpio_req.valid, error: 1'b0,
                      rdata: gpio_req.wdata ^ gpio_req.addr};
  assign timer_rsp = '{ready: timer_req.valid, error: 1'b0,
                       rdata: timer_req.wdata ^ timer_req.addr};
  always @(posedge clk_i) begin
    if (!rst_ni) begin
      gpio_count <= 0;
      timer_count <= 0;
      stalled <= 0;
    end else begin
      if (stalled && gpio_req !== stalled_req) $fatal(1, "Request changed under stall");
      stalled <= gpio_req.valid && !gpio_rsp.ready;
      stalled_req <= gpio_req;
      if (gpio_req.valid && gpio_rsp.ready) begin
        if (gpio_req.wstrb != 4'b0101) $fatal(1, "Byte enable not preserved");
        gpio_count <= gpio_count + 1;
      end
      if (timer_req.valid && timer_rsp.ready) timer_count <= timer_count + 1;
    end
  end

  task automatic transact(input bit second, input logic [31:0] addr,
                          input logic [31:0] data, input bit error_expected);
    reg_req_t req;
    reg_rsp_t rsp;
    req = '{valid: 1, write: 1, addr: addr, wdata: data, wstrb: 4'b0101};
    @(negedge clk_i);
    if (second) b_req = req; else a_req = req;
    do begin
      @(posedge clk_i);
      rsp = second ? b_rsp : a_rsp;
    end while (!rsp.ready);
    if (rsp.error !== error_expected ||
        rsp.rdata !== (error_expected ? 32'hffffffff : data ^ addr))
      $fatal(1, "Incorrect response ownership or decode");
    @(negedge clk_i);
    if (second) b_req = '0; else a_req = '0;
  endtask

  initial begin
    a_req = '0;
    b_req = '0;
    repeat (3) @(negedge clk_i);
    rst_ni = 1;
    // Host B cannot access timer; the upper boundary is accessible to host A.
    transact(1, 32'hfffffffc, 32'h1234, 1);
    if (timer_count != 0 || gpio_count != 0) $fatal(1, "Forbidden request escaped decode");
    transact(0, 32'hfffffffc, 32'h5678, 0);
    transact(0, 32'h80000010, 32'h1234, 1);
    // Two hosts contend for the same device, which holds ready low.
    fork
      transact(0, 32'h80000000, 32'h11223344, 0);
      begin
        repeat (8) @(negedge clk_i);
        transact(1, 32'h80000004, 32'h55667788, 0);
      end
      begin
        repeat (16) @(negedge clk_i);
        gpio_ready = 1;
      end
    join
    if (gpio_count != 2 || timer_count != 1) $fatal(1, "Lost or duplicated transaction");
    // Abort a stalled request by resetting every participant, then restart.
    @(negedge clk_i);
    gpio_ready = 0;
    a_req = '{valid: 1, write: 1, addr: 32'h80000000, wdata: 32'hdeadbeef, wstrb: 4'b0101};
    repeat (8) @(negedge clk_i);
    rst_ni = 0;
    a_req = '0;
    repeat (3) @(negedge clk_i);
    rst_ni = 1;
    gpio_ready = 1;
    repeat (3) @(negedge clk_i);
    if (gpio_count != 0) $fatal(1, "Aborted request replayed after reset");
    transact(1, 32'h80000008, 32'hcafebabe, 0);
    if (gpio_count != 1) $fatal(1, "Reset recovery failed");
    $display("REG_IFACE_FABRIC_PASS");
    $finish;
  end
  initial begin
    #10000;
    $fatal(1, "Timeout waiting for fabric completion");
  end
endmodule
