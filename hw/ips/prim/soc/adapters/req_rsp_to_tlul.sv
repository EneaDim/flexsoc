// Convert a native request/response endpoint to OpenTitan TL-UL.
// A grant consumes one credit until the D-channel response. OpenTitan's host
// adapter owns encoding and integrity generation; admission remains local.
module req_rsp_to_tlul #(
  parameter bit Instruction = 1'b0
) (
  // Clock and reset
  input  logic              clk_i,
  input  logic              rst_ni,

  // Native request/response interface
  input  logic              req_i,
  output logic              gnt_o,
  input  logic [31:0]       addr_i,
  input  logic              we_i,
  input  logic [31:0]       wdata_i,
  input  logic [3:0]        be_i,
  output logic              valid_o,
  output logic [31:0]       rdata_o,
  output logic              err_o,

  // TL-UL host interface
  output tlul_pkg::tl_h2d_t tl_o,
  input  tlul_pkg::tl_d2h_t tl_i
);

  ///////////////////////
  // Admission control //
  ///////////////////////

  logic pending_q;
  logic adapter_req, adapter_gnt;

  assign adapter_req = rst_ni && !pending_q && req_i;
  assign gnt_o = rst_ni && !pending_q && adapter_gnt;

  // Retire the existing request before granting another one. A coincident
  // grant and response leaves no outstanding transaction.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      pending_q <= 1'b0;
    end else if (valid_o) begin
      pending_q <= 1'b0;
    end else if (adapter_req && adapter_gnt) begin
      pending_q <= 1'b1;
    end
  end

  //////////////////////
  // Native TL adapter //
  //////////////////////

  // Response integrity checking is outside the current peripheral profile.
  // Do not duplicate TL-UL protocol or integrity generation logic.
  tlul_adapter_host #(
    .MAX_REQS              (1),
    .EnableCmdIntgGen      (1'b1),
    .EnableDataIntgGen     (1'b1),
    .EnableRspIntgCheck    (1'b0),
    .EnableRspDataIntgCheck(1'b0)
  ) u_adapter (
    .clk_i,
    .rst_ni,
    .req_i       (adapter_req),
    .gnt_o       (adapter_gnt),
    .addr_i,
    .we_i,
    .wdata_i,
    .be_i,
    .valid_o,
    .rdata_o,
    .err_o,
    .wdata_intg_i('0),
    .rdata_intg_o(),
    .intg_err_o  (),
    .instr_type_i(Instruction ? prim_mubi_pkg::MuBi4True : prim_mubi_pkg::MuBi4False),
    .tl_o,
    .tl_i
  );

endmodule
