// Synchronous stack with explicit push/pop requests and a live top-word view.
// The top may change on a push, so it is not a streaming ready/valid output.
// On simultaneous push and pop, replace the old top with the incoming word.
module fx_prim_lifo #(
  parameter int unsigned Depth = 12,
  parameter int unsigned DataWidth = 8,
  localparam int unsigned CountWidth = (Depth > 0) ? $clog2(Depth + 1) : 1,
  localparam int unsigned AddrWidth = (Depth > 1) ? $clog2(Depth) : 1
) (
  input  logic                 clk_i,
  input  logic                 rst_ni,
  input  logic                 push_i,
  input  logic                 pop_i,
  input  logic [DataWidth-1:0] wdata_i,
  output logic [DataWidth-1:0] rdata_o,
  output logic                 full_o,
  output logic                 empty_o
);

  if ((Depth == 0) || (DataWidth == 0)) begin : gen_invalid
    initial $fatal(1, "fx_prim_lifo: invalid depth or width");
  end

  logic [DataWidth-1:0] mem[Depth];
  logic [CountWidth-1:0] count_q;
  logic [AddrWidth-1:0] top_addr, write_addr;
  logic push, pop;

  assign empty_o = (count_q == '0);
  assign full_o  = (count_q == CountWidth'(Depth));
  assign pop  = rst_ni && pop_i && !empty_o;
  assign push = rst_ni && push_i && (!full_o || pop);

  assign top_addr   = AddrWidth'(count_q - 1'b1);
  assign write_addr = pop ? top_addr : AddrWidth'(count_q);
  assign rdata_o    = empty_o ? '0 : mem[top_addr];

  always_ff @(posedge clk_i) begin
    if (push) begin
      mem[write_addr] <= wdata_i;
    end
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      count_q <= '0;
    end else begin
      unique case ({push, pop})
        2'b10: count_q <= count_q + 1'b1;
        2'b01: count_q <= count_q - 1'b1;
        default: ;
      endcase
    end
  end

endmodule
