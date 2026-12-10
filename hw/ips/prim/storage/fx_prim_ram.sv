// Single-port synchronous RAM with byte write enables.
// A read updates the output on the rising edge; a write holds the read data.
// Reset clears only the read output, not the storage array. This preserves RAM
// contents across reset and avoids reset logic on inferred memory cells.
module fx_prim_ram #(
  parameter int unsigned DataWidth = 32,
  parameter int unsigned Depth = 65536,
  parameter string InitFile = "",
  localparam int unsigned AddrWidth = (Depth > 1) ? $clog2(Depth) : 1,
  localparam int unsigned ByteCount = DataWidth / 8
) (
  input  logic                 clk_i,
  input  logic                 rst_ni,
  input  logic                 en_i,
  input  logic                 we_i,
  input  logic [AddrWidth-1:0] addr_i,
  input  logic [DataWidth-1:0] wdata_i,
  input  logic [ByteCount-1:0] be_i,
  output logic [DataWidth-1:0] rdata_o
);

  // An enabled access must address an existing word. Reject invalid parameter
  // combinations at elaboration; out-of-range accesses leave storage intact.
  if ((Depth == 0) || (DataWidth < 8) || ((DataWidth % 8) != 0)) begin : gen_invalid
    initial $fatal(1, "fx_prim_ram: invalid depth or byte-lane width");
  end

  logic [DataWidth-1:0] mem[0:Depth-1];
  logic access_en;

  assign access_en = en_i && (32'(addr_i) < Depth);

  // Optional initial contents for simulation and memory initialization flows.
  initial begin
    if (InitFile != "") begin
      $readmemh(InitFile, mem);
    end
  end

  // Keep the memory write process synchronous for RAM inference.
  always_ff @(posedge clk_i) begin
    if (rst_ni && access_en && we_i) begin
      for (int unsigned lane = 0; lane < ByteCount; lane++) begin
        if (be_i[lane]) begin
          mem[addr_i][8 * lane +: 8] <= wdata_i[8 * lane +: 8];
        end
      end
    end
  end

  // The synchronous output reset preserves the existing primitive timing.
  always_ff @(posedge clk_i) begin
    if (!rst_ni) begin
      rdata_o <= '0;
    end else if (access_en && !we_i) begin
      rdata_o <= mem[addr_i];
    end
  end

endmodule
