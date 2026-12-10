// Convert native request/response transactions to AXI4-Lite.
// Capture one native request on grant. AW, W and AR retire independently;
// the captured payload remains stable until the corresponding handshake.
// A new request is not admitted until the B or R response has completed.
module req_rsp_to_axi_lite #(
  parameter type ReqT = logic,
  parameter type RspT = logic,
  parameter bit Instruction = 1'b0
) (
  // Clock and reset
  input  logic        clk_i,
  input  logic        rst_ni,

  // Native request/response interface
  input  logic        req_i,
  output logic        gnt_o,
  input  logic [31:0] addr_i,
  input  logic        we_i,
  input  logic [31:0] wdata_i,
  input  logic [3:0]  be_i,
  output logic        valid_o,
  output logic [31:0] rdata_o,
  output logic        err_o,

  // AXI4-Lite host interface
  output ReqT         axi_req_o,
  input  RspT         axi_rsp_i
);

  ReqT req_q, req_d;
  logic busy_q, busy_d;
  logic valid_q, valid_d;
  logic [31:0] rdata_q, rdata_d;
  logic err_q, err_d;

  assign axi_req_o = req_q;
  assign gnt_o    = rst_ni && !busy_q && req_i;
  assign valid_o  = valid_q;
  assign rdata_o  = rdata_q;
  assign err_o    = err_q;

  /////////////////////////
  // Transaction control //
  /////////////////////////

  always_comb begin
    req_d   = req_q;
    busy_d  = busy_q;
    valid_d = 1'b0;
    rdata_d = rdata_q;
    err_d   = err_q;

    if (gnt_o) begin
      // Capture the entire payload before asserting any AXI request channel.
      busy_d = 1'b1;
      req_d = '{
          aw:       '{addr: addr_i, prot: '0},
          aw_valid: we_i,
          w:        '{data: wdata_i, strb: be_i},
          w_valid:  we_i,
          b_ready:  we_i,
          ar:       '{addr: addr_i, prot: (Instruction ? 3'b100 : 3'b000)},
          ar_valid: !we_i,
          r_ready:  !we_i
      };
    end else if (busy_q) begin
      // The address and write data channels need not handshake together.
      if (axi_rsp_i.aw_ready) begin
        req_d.aw_valid = 1'b0;
      end
      if (axi_rsp_i.w_ready) begin
        req_d.w_valid = 1'b0;
      end
      if (axi_rsp_i.ar_ready) begin
        req_d.ar_valid = 1'b0;
      end

      // Convert exactly one completed AXI response into a native pulse.
      if (axi_rsp_i.b_valid && req_q.b_ready) begin
        busy_d        = 1'b0;
        req_d.b_ready = 1'b0;
        valid_d       = 1'b1;
        rdata_d       = '0;
        err_d         = axi_rsp_i.b.resp != axi_pkg::RESP_OKAY;
      end else if (axi_rsp_i.r_valid && req_q.r_ready) begin
        busy_d        = 1'b0;
        req_d.r_ready = 1'b0;
        valid_d       = 1'b1;
        // Preserve the native unmapped-read value independently of the fabric.
        rdata_d = (axi_rsp_i.r.resp == axi_pkg::RESP_DECERR) ?
                  32'hffffffff : axi_rsp_i.r.data;
        err_d = axi_rsp_i.r.resp != axi_pkg::RESP_OKAY;
      end
    end
  end

  //////////////////////
  // Transaction state //
  //////////////////////

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      busy_q  <= 1'b0;
      req_q   <= '0;
      valid_q <= 1'b0;
      rdata_q <= '0;
      err_q   <= 1'b0;
    end else begin
      busy_q  <= busy_d;
      req_q   <= req_d;
      valid_q <= valid_d;
      rdata_q <= rdata_d;
      err_q   <= err_d;
    end
  end

endmodule
