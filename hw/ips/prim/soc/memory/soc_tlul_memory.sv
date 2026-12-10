// TL-UL memory endpoint composed from the native OpenTitan SRAM adapter and
// shared synchronous storage. The upstream adapter owns response ordering,
// size and mask checks, and protocol errors including forbidden ROM writes.
module soc_tlul_memory #(
  parameter int unsigned Words = 1024,
  parameter bit ReadOnly = 1'b0,
  parameter int unsigned ImageWords = 1,
  parameter logic [ImageWords * 32-1:0] Image = '0,
  localparam int unsigned AddrWidth = $clog2(Words)
) (
  input  logic              clk_i,
  input  logic              rst_ni,
  input  tlul_pkg::tl_h2d_t tl_i,
  output tlul_pkg::tl_d2h_t tl_o
);

  logic req, we, rvalid;
  logic [AddrWidth-1:0] addr;
  logic [31:0] wdata, wmask, rdata;
  logic [3:0] be;

  //////////////////////////
  // Native SRAM adapter //
  //////////////////////////

  // A TL-UL write mask repeats the enable for all eight bits of a byte.
  for (genvar lane = 0; lane < 4; lane++) begin : gen_byte_enable
    assign be[lane] = wmask[8 * lane];
  end

  tlul_adapter_sram #(
    .SramAw           (AddrWidth),
    .SramBusBankAW    (AddrWidth),
    .SramDw           (32),
    .Outstanding      (1),
    .ByteAccess       (1'b1),
    .ErrOnWrite       (ReadOnly),
    .CmdIntgCheck     (1'b1),
    .EnableRspIntgGen (1'b1),
    .EnableDataIntgGen(1'b1)
  ) u_adapter (
    .clk_i,
    .rst_ni,
    .tl_i,
    .tl_o,
    .en_ifetch_i(ReadOnly ? prim_mubi_pkg::MuBi4True :
                                             prim_mubi_pkg::MuBi4False),
    .req_o                     (req),
    .req_type_o                (),
    .gnt_i                     (rst_ni),
    .we_o                      (we),
    .addr_o                    (addr),
    .wdata_o                   (wdata),
    .wmask_o                   (wmask),
    .intg_error_o              (),
    .rdata_i                   (rdata),
    .rvalid_i                  (rvalid),
    .rerror_i                  (2'b00),
    .compound_txn_in_progress_o(),
    .readback_en_i             (prim_mubi_pkg::MuBi4False),
    .readback_error_o          (),
    .wr_collision_i            (1'b0),
    .write_pending_i           (1'b0)
  );

  ////////////////////////
  // Shared RAM or ROM //
  ////////////////////////

  // The TL-UL adapter acknowledges writes itself. Storage only responds to reads.
  soc_memory #(
    .Words         (Words),
    .ReadOnly      (ReadOnly),
    .RespondOnWrite(1'b0),
    .ImageWords    (ImageWords),
    .Image         (Image)
  ) u_storage (
    .clk_i,
    .rst_ni,
    .req_i   (req),
    .we_i    (we),
    .addr_i  (addr),
    .wdata_i (wdata),
    .be_i    (be),
    .rvalid_o(rvalid),
    .rdata_o (rdata)
  );

endmodule
