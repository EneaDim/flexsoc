// RegIface memory endpoint. The master holds its payload until ready.
// The shared storage receives a single request; its response completes the
// register transaction. ROM writes return an error without altering storage.
module soc_reg_memory #(
  parameter type ReqT = logic,
  parameter type RspT = logic,
  parameter int unsigned Words = 1024,
  parameter bit ReadOnly = 1'b0,
  parameter int unsigned ImageWords = 1,
  parameter logic [ImageWords * 32-1:0] Image = '0,
  localparam int unsigned AddrWidth = $clog2(Words)
) (
  input  logic clk_i,
  input  logic rst_ni,
  input  ReqT  reg_req_i,
  output RspT  reg_rsp_o
);

  logic req, rvalid;
  logic [31:0] rdata;

  ////////////////////////////
  // Request and completion //
  ////////////////////////////

  // Do not issue the held RegIface request again during its completion.
  assign req = rst_ni && reg_req_i.valid && !rvalid;
  assign reg_rsp_o = '{
      ready: rst_ni && rvalid,
      error: ReadOnly && reg_req_i.write,
      rdata: reg_req_i.write ? 32'b0 : rdata
  };

  ////////////////////////
  // Shared RAM or ROM //
  ////////////////////////

  soc_memory #(
    .Words     (Words),
    .ReadOnly  (ReadOnly),
    .ImageWords(ImageWords),
    .Image     (Image)
  ) u_storage (
    .clk_i,
    .rst_ni,
    .req_i   (req),
    .we_i    (reg_req_i.write),
    .addr_i  (reg_req_i.addr[AddrWidth+1:2]),
    .wdata_i (reg_req_i.wdata),
    .be_i    (reg_req_i.wstrb),
    .rvalid_o(rvalid),
    .rdata_o (rdata)
  );

endmodule
