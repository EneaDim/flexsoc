// Ready/valid FIFO with a combinational head read and synchronous writes.
// In synchronous mode both clock inputs must be the same clock. Asynchronous
// mode requires a power-of-two depth >= 2 and coordinated reset of both domains.
// CDC implementation requires physical Gray-bus skew constraints; simulation
// alone does not establish metastability safety.
module fx_prim_fifo #(
  parameter int unsigned Depth = 16,
  parameter int unsigned DataWidth = 8,
  parameter bit Async = 1'b0,
  localparam int unsigned AddrWidth = (Depth > 1) ? $clog2(Depth) : 1
) (
  input  logic                 rd_clk_i,
  input  logic                 wr_clk_i,
  input  logic                 rst_ni,
  input  logic [DataWidth-1:0] wdata_i,
  input  logic                 wvalid_i,
  output logic                 wready_o,
  output logic [DataWidth-1:0] rdata_o,
  output logic                 rvalid_o,
  input  logic                 rready_i,
  output logic                 fifo_full_o,
  output logic                 fifo_empty_o
);

  if ((Depth == 0) || (DataWidth == 0) ||
      (Async && ((Depth < 2) || ((Depth & (Depth - 1)) != 0)))) begin : gen_invalid
    initial $fatal(1, "fx_prim_fifo: invalid depth or width");
  end

  logic [DataWidth-1:0] mem[Depth];
  logic [AddrWidth-1:0] write_addr, read_addr;
  logic push, pop;

  assign wready_o = rst_ni && !fifo_full_o;
  assign rvalid_o = rst_ni && !fifo_empty_o;
  assign push = wvalid_i && wready_o;
  assign pop  = rvalid_o && rready_i;

  // Do not advance the head until a read handshake completes. While stalled,
  // the writer cannot overwrite that entry because of the full check.
  assign rdata_o = rvalid_o ? mem[read_addr] : '0;

  always_ff @(posedge wr_clk_i) begin
    if (push) begin
      mem[write_addr] <= wdata_i;
    end
  end

  if (Async) begin : gen_async
    ///////////////////////////
    // Asynchronous pointers //
    ///////////////////////////

    localparam int unsigned PtrWidth = AddrWidth + 1;
    localparam logic [PtrWidth-1:0] FullMask = PtrWidth'(3) << (PtrWidth - 2);
    logic [PtrWidth-1:0] wr_bin_q, rd_bin_q;
    logic [PtrWidth-1:0] wr_bin_d, rd_bin_d;
    logic [PtrWidth-1:0] wr_gray_q, rd_gray_q;
    logic [PtrWidth-1:0] wr_gray_d, rd_gray_d;
    logic [PtrWidth-1:0] wr_gray_sync, rd_gray_sync;

    assign wr_bin_d = wr_bin_q + PtrWidth'(push);
    assign rd_bin_d = rd_bin_q + PtrWidth'(pop);
    assign write_addr = wr_bin_q[AddrWidth-1:0];
    assign read_addr  = rd_bin_q[AddrWidth-1:0];

    fx_prim_bin2gray #(.Width(PtrWidth)) u_wr_gray (
      .binary_i(wr_bin_d),
      .gray_o  (wr_gray_d)
    );
    fx_prim_bin2gray #(.Width(PtrWidth)) u_rd_gray (
      .binary_i(rd_bin_d),
      .gray_o  (rd_gray_d)
    );

    always_ff @(posedge wr_clk_i or negedge rst_ni) begin
      if (!rst_ni) begin
        wr_bin_q  <= '0;
        wr_gray_q <= '0;
      end else begin
        wr_bin_q  <= wr_bin_d;
        wr_gray_q <= wr_gray_d;
      end
    end

    always_ff @(posedge rd_clk_i or negedge rst_ni) begin
      if (!rst_ni) begin
        rd_bin_q  <= '0;
        rd_gray_q <= '0;
      end else begin
        rd_bin_q  <= rd_bin_d;
        rd_gray_q <= rd_gray_d;
      end
    end

    fx_prim_ff_2sync #(.Width(PtrWidth)) u_wr_sync (
      .clk_i(rd_clk_i),
      .rst_ni,
      .d_i  (wr_gray_q),
      .q_o  (wr_gray_sync)
    );
    fx_prim_ff_2sync #(.Width(PtrWidth)) u_rd_sync (
      .clk_i(wr_clk_i),
      .rst_ni,
      .d_i  (rd_gray_q),
      .q_o  (rd_gray_sync)
    );

    // Opposite wrap bit in binary corresponds to the two inverted Gray MSBs.
    assign fifo_full_o  = (wr_gray_q == (rd_gray_sync ^ FullMask));
    assign fifo_empty_o = (rd_gray_q == wr_gray_sync);

  end else begin : gen_sync
    //////////////////////////
    // Synchronous pointers //
    //////////////////////////

    localparam int unsigned CountWidth = (Depth > 0) ? $clog2(Depth + 1) : 1;
    logic [CountWidth-1:0] count_q;
    logic [AddrWidth-1:0] wr_addr_q, rd_addr_q;
    logic unused_rd_clk;

    assign unused_rd_clk = rd_clk_i;
    assign write_addr = wr_addr_q;
    assign read_addr  = rd_addr_q;
    assign fifo_full_o  = (count_q == CountWidth'(Depth));
    assign fifo_empty_o = (count_q == '0);

    always_ff @(posedge wr_clk_i or negedge rst_ni) begin
      if (!rst_ni) begin
        wr_addr_q <= '0;
        rd_addr_q <= '0;
        count_q   <= '0;
      end else begin
        if (push) begin
          wr_addr_q <= (wr_addr_q == AddrWidth'(Depth - 1)) ? '0 : wr_addr_q + 1'b1;
        end
        if (pop) begin
          rd_addr_q <= (rd_addr_q == AddrWidth'(Depth - 1)) ? '0 : rd_addr_q + 1'b1;
        end
        unique case ({push, pop})
          2'b10: count_q <= count_q + 1'b1;
          2'b01: count_q <= count_q - 1'b1;
          default: ;
        endcase
      end
    end
  end

endmodule
