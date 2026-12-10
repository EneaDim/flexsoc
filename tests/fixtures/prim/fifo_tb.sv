// Exercise actual FIFO storage and pointer wrap, not a software queue model.
// Distinct read/write clocks are used for Async=1.
module fifo_tb #(
  parameter int unsigned Depth = 4,
  parameter bit Async = 1'b0
);
  logic wr_clk = 1'b0;
  logic independent_clk = 1'b0;
  always #5 wr_clk = !wr_clk;
  always #7 independent_clk = !independent_clk;
  logic rd_clk;
  assign rd_clk = Async ? independent_clk : wr_clk;

  logic rst_n;
  logic wvalid, wready, rvalid, rready, full, empty;
  logic [15:0] wdata, rdata;

  fx_prim_fifo #(
    .Depth    (Depth),
    .DataWidth(16),
    .Async    (Async)
  ) u_fifo (
    .wr_clk_i    (wr_clk),
    .rd_clk_i    (rd_clk),
    .rst_ni      (rst_n),
    .wdata_i     (wdata),
    .wvalid_i    (wvalid),
    .wready_o    (wready),
    .rdata_o     (rdata),
    .rvalid_o    (rvalid),
    .rready_i    (rready),
    .fifo_full_o (full),
    .fifo_empty_o(empty)
  );

  task automatic push_word(input logic [15:0] value);
    @(negedge wr_clk);
    wdata = value;
    wvalid = 1'b1;
    do begin
      @(posedge wr_clk);
    end while (!wready);
    @(negedge wr_clk);
    wvalid = 1'b0;
  endtask

  task automatic pop_word(input logic [15:0] expected);
    @(negedge rd_clk);
    rready = 1'b1;
    do begin
      @(posedge rd_clk);
    end while (!rvalid);
    assert (rdata == expected)
      else $fatal(1, "FIFO ordering: expected %h, got %h", expected, rdata);
    @(negedge rd_clk);
    rready = 1'b0;
  endtask

  initial begin
    rst_n = 1'b0;
    wvalid = 1'b0;
    wdata = '0;
    rready = 1'b0;
    repeat (3) @(negedge wr_clk);
    rst_n = 1'b1;
    repeat (3) @(negedge rd_clk);
    assert (empty && !rvalid && !full) else $fatal(1, "FIFO reset");

    // Fill/drain every physical slot repeatedly, even at non-power-of-two
    // synchronous depths. A stalled reader must see a stable valid payload.
    for (int unsigned round = 0; round < 3; round++) begin
      for (int unsigned i = 0; i < Depth; i++) begin
        push_word(16'(round * Depth + i + 1));
      end
      @(negedge wr_clk);
      assert (full && !wready) else $fatal(1, "FIFO full capacity");
      wvalid = 1'b1;
      wdata = 16'hdead;
      repeat (3) @(negedge wr_clk);
      assert (full && !wready) else $fatal(1, "FIFO accepted an extra write");
      wvalid = 1'b0;
      repeat (3) @(negedge rd_clk);
      assert (rvalid && rdata == 16'(round * Depth + 1))
        else $fatal(1, "FIFO valid depends on ready or payload changed while stalled");
      for (int unsigned i = 0; i < Depth; i++) begin
        pop_word(16'(round * Depth + i + 1));
      end
      repeat (3) @(negedge rd_clk);
      assert (empty && !rvalid) else $fatal(1, "FIFO empty after drain");
      repeat (3) @(negedge wr_clk);
      assert (wready && !full) else $fatal(1, "FIFO full flag did not clear");
    end

    // Concurrent producer and consumer with independent pauses.
    fork
      begin : producer
        for (int unsigned i = 0; i < 32; i++) begin
          push_word(16'(i + 100));
          repeat (i % 3) @(negedge wr_clk);
        end
      end
      begin : consumer
        for (int unsigned i = 0; i < 32; i++) begin
          repeat (i % 4) @(negedge rd_clk);
          pop_word(16'(i + 100));
        end
      end
    join
    repeat (3) @(negedge rd_clk);
    assert (empty && !rvalid) else $fatal(1, "FIFO concurrent transfer lost data");

    // Reset flushes the pointers, not the physical storage.
    push_word(16'hcafe);
    @(negedge wr_clk);
    rst_n = 1'b0;
    repeat (3) @(negedge wr_clk);
    rst_n = 1'b1;
    repeat (3) @(negedge rd_clk);
    assert (empty && !rvalid) else $fatal(1, "FIFO reset did not flush pending data");
    push_word(16'h1234);
    pop_word(16'h1234);
    $display("PRIMITIVE_FIFO_PASS");
    $finish;
  end

  initial begin
    #100000;
    $fatal(1, "FIFO test timed out");
  end
endmodule
