// Test explicit stack operations, including replacement during a simultaneous
// push/pop and depth-one/non-power-of-two capacity.
module lifo_tb #(parameter int unsigned Depth = 3);
  logic clk = 1'b0;
  always #5 clk = !clk;
  logic rst_n, push, pop, full, empty;
  logic [7:0] wdata, rdata;

  fx_prim_lifo #(.Depth(Depth)) u_stack (
    .clk_i  (clk),
    .rst_ni (rst_n),
    .push_i (push),
    .pop_i  (pop),
    .wdata_i(wdata),
    .rdata_o(rdata),
    .full_o (full),
    .empty_o(empty)
  );

  task automatic step(input logic push_value, input logic pop_value,
                      input logic [7:0] word);
    @(negedge clk);
    push = push_value;
    pop = pop_value;
    wdata = word;
    @(posedge clk);
    #1;
    push = 1'b0;
    pop = 1'b0;
  endtask

  initial begin
    rst_n = 1'b0;
    push = 1'b0;
    pop = 1'b0;
    wdata = '0;
    repeat (2) @(negedge clk);
    rst_n = 1'b1;
    step(1'b0, 1'b1, '0);
    assert (empty && rdata == '0) else $fatal(1, "empty pop");
    for (int unsigned i = 0; i < Depth; i++) begin
      step(1'b1, 1'b0, 8'(i + 1));
      assert (!empty && rdata == 8'(i + 1)) else $fatal(1, "stack push");
    end
    assert (full) else $fatal(1, "stack capacity");
    step(1'b1, 1'b0, 8'hff);
    assert (full && rdata == 8'(Depth)) else $fatal(1, "full push overwrote top");
    step(1'b1, 1'b1, 8'ha5);
    assert (full && rdata == 8'ha5) else $fatal(1, "stack replace top");
    for (int unsigned i = Depth; i > 0; i--) begin
      step(1'b0, 1'b1, '0);
      assert (rdata == 8'(i - 1)) else $fatal(1, "LIFO ordering");
    end
    assert (empty && !full) else $fatal(1, "stack empty after drain");
    step(1'b1, 1'b1, 8'h5a);
    assert (!empty && rdata == 8'h5a) else $fatal(1, "push/pop while empty");
    @(negedge clk);
    rst_n = 1'b0;
    @(posedge clk);
    #1;
    assert (empty && !full) else $fatal(1, "stack reset");
    $display("PRIMITIVE_LIFO_PASS");
    $finish;
  end

  initial begin
    #10000;
    $fatal(1, "LIFO test timed out");
  end
endmodule
