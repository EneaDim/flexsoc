// Compose a RAM or ROM primitive with a fabric-independent response-valid bit.
// Each request consumes one clock edge. A write completion is optional because
// TL-UL's SRAM adapter generates its own write acknowledgement. Protocol-level
// error reporting (including writes to ROM) belongs to the device adapter.
module soc_memory #(
  parameter int unsigned DataWidth = 32,
  parameter int unsigned Words = 1024,
  parameter bit ReadOnly = 1'b0,
  parameter bit RespondOnWrite = 1'b1,
  parameter int unsigned ImageWords = 1,
  parameter logic [ImageWords * DataWidth-1:0] Image = '0,
  localparam int unsigned AddrWidth = (Words > 1) ? $clog2(Words) : 1
) (
  input  logic                   clk_i,
  input  logic                   rst_ni,
  input  logic                   req_i,
  input  logic                   we_i,
  input  logic [AddrWidth-1:0]   addr_i,
  input  logic [DataWidth-1:0]   wdata_i,
  input  logic [DataWidth/8-1:0] be_i,
  output logic                   rvalid_o,
  output logic [DataWidth-1:0]   rdata_o
);

  // The fabric uses aligned power-of-two apertures, so every word address
  // is valid. Standalone primitives may also use non-power-of-two depths.
  if ((Words < 2) || ((Words & (Words - 1)) != 0)) begin : gen_invalid
    initial $fatal(1, "soc_memory: Words must be a power of two greater than one");
  end

  ///////////////////////
  // Storage selection //
  ///////////////////////

  if (ReadOnly) begin : gen_rom
    fx_prim_rom #(
      .DataWidth (DataWidth),
      .Depth     (Words),
      .ImageWords(ImageWords),
      .Image     (Image)
    ) u_rom (
      .clk_i,
      .rst_ni,
      .en_i(req_i && !we_i),
      .addr_i,
      .rdata_o
    );
  end else begin : gen_ram
    fx_prim_ram #(
      .DataWidth(DataWidth),
      .Depth    (Words)
    ) u_ram (
      .clk_i,
      .rst_ni,
      .en_i(req_i),
      .we_i,
      .addr_i,
      .wdata_i,
      .be_i,
      .rdata_o
    );
  end

  /////////////////////////
  // Response generation //
  /////////////////////////

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      rvalid_o <= 1'b0;
    end else begin
      rvalid_o <= req_i && (!we_i || RespondOnWrite);
    end
  end

endmodule
