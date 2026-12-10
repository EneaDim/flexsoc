// Single-port synchronous ROM. The default image is supplied at elaboration;
// an optional VMEM file can provide initial contents for standalone use.
// The output holds its value while reads are disabled. Storage is immutable.
module fx_prim_rom #(
  parameter int unsigned DataWidth = 32,
  parameter int unsigned Depth = 65536,
  parameter string InitFile = "",
  parameter int unsigned ImageWords = 1,
  parameter logic [ImageWords * DataWidth-1:0] Image = '0,
  localparam int unsigned AddrWidth = (Depth > 1) ? $clog2(Depth) : 1
) (
  input  logic                 clk_i,
  input  logic                 rst_ni,
  input  logic                 en_i,
  input  logic [AddrWidth-1:0] addr_i,
  output logic [DataWidth-1:0] rdata_o
);

  if ((Depth == 0) || (DataWidth == 0) ||
      (ImageWords == 0) || (ImageWords > Depth)) begin : gen_invalid
    initial $fatal(1, "fx_prim_rom: invalid depth or width");
  end

  logic [DataWidth-1:0] read_data;

  // Choose the image source at elaboration. The output timing is identical
  // for both sources; SoC builds use the parameter image, not a runtime file.
  if (InitFile == "") begin : gen_image
    // Word zero occupies the least-significant DataWidth bits.
    // Uninitialized words in the ROM aperture read as zero.
    if (ImageWords == 1) begin : gen_single_word
      assign read_data = (addr_i == '0) ? Image : '0;
    end else begin : gen_multiple_words
      localparam int unsigned ImageAddrWidth = $clog2(ImageWords);
      logic [ImageWords-1:0][DataWidth-1:0] image_words;

      assign image_words = Image;
      assign read_data = (32'(addr_i) < ImageWords) ?
                         image_words[ImageAddrWidth'(addr_i)] : '0;
    end
  end else begin : gen_file
    logic [DataWidth-1:0] mem[0:Depth-1];

    initial begin
      $readmemh(InitFile, mem);
    end

    assign read_data = mem[addr_i];
  end

  always_ff @(posedge clk_i) begin
    if (!rst_ni) begin
      rdata_o <= '0;
    end else if (en_i && (32'(addr_i) < Depth)) begin
      rdata_o <= read_data;
    end
  end

endmodule
