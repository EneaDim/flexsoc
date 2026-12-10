// Directed native simulation of the common storage, independent of any fabric.
module storage_tb #(parameter int unsigned DataWidth = 32);
  localparam int unsigned Bytes = DataWidth / 8;
  localparam logic [DataWidth-1:0] Word0 = DataWidth'(64'h0123456789abcdef);
  localparam logic [DataWidth-1:0] Word1 = DataWidth'(64'hfedcba9876543210);
  logic clk_i = 1'b0;
  always #5 clk_i = !clk_i;
  logic rst_ni, req_i, we_i;
  logic [1:0] addr_i;
  logic [DataWidth-1:0] wdata_i, ram_data, tl_data, rom_data;
  logic [Bytes-1:0] be_i;
  logic ram_valid, tl_valid, rom_valid;
  logic [DataWidth-1:0] file_ram_data, file_rom_data, single_rom_data;

  // Standalone primitives exercise file initialization and non-power-of-two depth.
  fx_prim_ram #(
    .DataWidth(DataWidth),
    .Depth(3),
    .InitFile("init.hex")
  ) u_file_ram (
    .clk_i,
    .rst_ni,
    .en_i(req_i),
    .we_i,
    .addr_i,
    .wdata_i,
    .be_i,
    .rdata_o(file_ram_data)
  );
  fx_prim_rom #(
    .DataWidth(DataWidth),
    .Depth(3),
    .InitFile("init.hex")
  ) u_file_rom (
    .clk_i,
    .rst_ni,
    .en_i(req_i && !we_i),
    .addr_i,
    .rdata_o(file_rom_data)
  );

  // AXI/RegIface complete writes; TL-UL storage returns read responses only.
  soc_memory #(.DataWidth(DataWidth), .Words(4)) u_ram (
    .clk_i, .rst_ni, .req_i, .we_i, .addr_i, .wdata_i, .be_i,
    .rvalid_o(ram_valid), .rdata_o(ram_data)
  );
  soc_memory #(.DataWidth(DataWidth), .Words(4), .RespondOnWrite(1'b0)) u_tl_ram (
    .clk_i, .rst_ni, .req_i, .we_i, .addr_i, .wdata_i, .be_i,
    .rvalid_o(tl_valid), .rdata_o(tl_data)
  );
  soc_memory #(
    .DataWidth (DataWidth),
    .Words     (4),
    .ReadOnly  (1'b1),
    .ImageWords(2),
    .Image     ({Word1, Word0})
  ) u_rom (
    .clk_i, .rst_ni, .req_i, .we_i, .addr_i, .wdata_i, .be_i,
    .rvalid_o(rom_valid), .rdata_o(rom_data)
  );

  // Exercise the one-word packed image that previously triggered Verilator's
  // sparse array-initialization error, at both 32 and 64 bits.
  fx_prim_rom #(
    .DataWidth (DataWidth),
    .Depth     (4),
    .ImageWords(1),
    .Image     (Word0)
  ) u_single_rom (
    .clk_i,
    .rst_ni,
    .en_i(req_i && !we_i),
    .addr_i,
    .rdata_o(single_rom_data)
  );

  task automatic transfer(input logic write, input logic [1:0] address,
                          input logic [DataWidth-1:0] data,
                          input logic [Bytes-1:0] lanes);
    @(negedge clk_i);
    req_i = 1'b1;
    we_i = write;
    addr_i = address;
    wdata_i = data;
    be_i = lanes;
    @(posedge clk_i);
    #1;
    assert (ram_valid && rom_valid && tl_valid == !write)
      else $fatal(1, "incorrect completion policy");
  endtask

  initial begin
    rst_ni = 1'b0;
    req_i = 1'b0;
    we_i = 1'b0;
    addr_i = '0;
    wdata_i = '0;
    be_i = '0;
    repeat (2) @(negedge clk_i);
    rst_ni = 1'b1;
    transfer(1'b0, 2'd2, '0, '0);
    assert (file_ram_data == DataWidth'(32'h87654321) && file_rom_data == file_ram_data)
      else $fatal(1, "file initialization mismatch");
    transfer(1'b1, 2'd3, '1, '1);
    transfer(1'b1, 2'd3, '0, Bytes'(1));
    transfer(1'b1, 2'd3, '0, '0);
    transfer(1'b0, 2'd3, '0, '0);
    assert (ram_data == ({DataWidth{1'b1}} << 8) && ram_data == tl_data && rom_data == '0)
      else $fatal(1, "byte lanes or zero-filled ROM mismatch");
    assert (file_ram_data == DataWidth'(32'h87654321) && file_rom_data == file_ram_data)
      else $fatal(1, "out-of-range access changed output");
    transfer(1'b0, 2'd2, '0, '0);
    assert (file_ram_data == DataWidth'(32'h87654321) && file_rom_data == file_ram_data)
      else $fatal(1, "out-of-range write aliased valid storage");
    transfer(1'b0, 2'd1, '0, '0);
    assert (rom_data == Word1 && single_rom_data == '0)
      else $fatal(1, "packed ROM word ordering, width or zero fill");
    transfer(1'b1, 2'd0, '0, '1);
    transfer(1'b0, 2'd0, '0, '0);
    assert (rom_data == Word0 && single_rom_data == Word0)
      else $fatal(1, "ROM write changed data");
    @(negedge clk_i);
    req_i = 1'b0;
    rst_ni = 1'b0;
    @(posedge clk_i);
    #1;
    assert (!ram_valid && !tl_valid && !rom_valid) else $fatal(1, "reset response");
    @(negedge clk_i);
    rst_ni = 1'b1;
    transfer(1'b0, 2'd3, '0, '0);
    assert (ram_data == ({DataWidth{1'b1}} << 8) && ram_data == tl_data)
      else $fatal(1, "RAM did not retain data across reset");
    @(negedge clk_i);
    req_i = 1'b0;
    @(posedge clk_i);
    #1;
    assert (!ram_valid && !tl_valid && !rom_valid) else $fatal(1, "unexpected idle response");
    assert (ram_data == ({DataWidth{1'b1}} << 8) && ram_data == tl_data)
      else $fatal(1, "disabled read changed output");
    $display("SOC_STORAGE_PASS");
    $finish;
  end
endmodule
