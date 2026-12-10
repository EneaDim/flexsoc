// Convert native request/response transactions to the PULP register interface.
// The native master holds its request until grant. RegIface completes on
// valid/ready; capture that response and return it on the following cycle.
module req_rsp_to_reg_iface #(
  parameter type ReqT = logic,
  parameter type RspT = logic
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

  // PULP register interface
  output ReqT         reg_req_o,
  input  RspT         reg_rsp_i
);

  ///////////////////////
  // Request and grant //
  ///////////////////////

  assign reg_req_o = '{
      valid: req_i && rst_ni,
      write: we_i,
      addr:  addr_i,
      wdata: wdata_i,
      wstrb: be_i
  };
  assign gnt_o = reg_req_o.valid && reg_rsp_i.ready;

  //////////////////////
  // Response capture //
  //////////////////////

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      valid_o <= 1'b0;
      rdata_o <= '0;
      err_o   <= 1'b0;
    end else begin
      valid_o <= gnt_o;
      if (gnt_o) begin
        rdata_o <= reg_rsp_i.rdata;
        err_o   <= reg_rsp_i.error;
      end
    end
  end

endmodule
