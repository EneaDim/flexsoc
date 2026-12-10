// FlexSoC integration wrapper for the pinned upstream Ibex RV32 core.
// This wrapper is fabric-independent: only native request/response ports leave it.
module ibex (
  input  logic        clk_i,
  input  logic        rst_ni,
  input  logic [31:0] boot_addr_i,
  input  logic        irq_timer_i,
  output logic        alert_o,

  // Native instruction master
  output logic        instr_req_o,
  input  logic        instr_gnt_i,
  input  logic        instr_rvalid_i,
  output logic [31:0] instr_addr_o,
  input  logic [31:0] instr_rdata_i,
  input  logic        instr_err_i,

  // Native data master
  output logic        data_req_o,
  input  logic        data_gnt_i,
  input  logic        data_rvalid_i,
  output logic        data_we_o,
  output logic [3:0]  data_be_o,
  output logic [31:0] data_addr_o,
  output logic [31:0] data_wdata_o,
  input  logic [31:0] data_rdata_i,
  input  logic        data_err_i
);

  // Register file connection. Use the upstream FF implementation; do not
  // duplicate the architectural register state or depend on cache RAM types.
  logic dummy_id, dummy_wb, rf_we;
  logic [4:0] rf_ra, rf_rb, rf_wa;
  logic [31:0] rf_a, rf_b, rf_w;
  logic [ibex_cheriot_pkg::REGCAP_W-1:0] cap_a, cap_b, cap_w;
  logic alert_minor, alert_internal, alert_bus, double_fault;
  assign alert_o = alert_minor | alert_internal | alert_bus | double_fault;

  ibex_register_file_ff #(
    .BaseIsa          (ibex_pkg::BaseIsaRV32I),
    .RV32E            (1'b0),
    .DataWidth        (32),
    .DummyInstructions(1'b0)
  ) u_register_file (
    .clk_i,
    .rst_ni,
    .test_en_i       (1'b0),
    .dummy_instr_id_i(dummy_id),
    .dummy_instr_wb_i(dummy_wb),
    .cheriot_enable_i(ibex_pkg::IbexMuBiOff),
    .raddr_a_i       (rf_ra),
    .rdata_a_o       (rf_a),
    .rcap_a_o        (cap_a),
    .raddr_b_i       (rf_rb),
    .rdata_b_o       (rf_b),
    .rcap_b_o        (cap_b),
    .waddr_a_i       (rf_wa),
    .wdata_a_i       (rf_w),
    .wcap_a_i        (cap_w),
    .we_a_i          (rf_we)
  );

  // First boot profile: RV32IMC, no CHERIoT, cache, lockstep or bus ECC.
  // The core fetches boot_addr_i + 0x80. The BSP supplies the vector table.
  // Fetch and data grants/returns are independent, and each fabric adapter
  // owns its own admission policy. No interconnect logic is inside the CPU.
  ibex_core #(
    .BaseIsa          (ibex_pkg::BaseIsaRV32I),
    .RV32E            (1'b0),
    .RV32M            (ibex_pkg::RV32MFast),
    .RV32B            (ibex_pkg::RV32BNone),
    .RV32ZC           (ibex_pkg::RV32Zca),
    .ICache           (1'b0),
    .ICacheECC        (1'b0),
    .SecureIbex       (1'b0),
    .DummyInstructions(1'b0),
    .RegFileECC       (1'b0),
    .MemECC           (1'b0),
    .PMPEnable        (1'b0),
    .DbgTriggerEn     (1'b0)
  ) u_core (
    .clk_i,
    .rst_ni,
    .hart_id_i        (32'b0),
    .boot_addr_i,
    .cheriot_enable_i (ibex_pkg::IbexMuBiOff),
    .instr_req_o,
    .instr_gnt_i,
    .instr_rvalid_i,
    .instr_addr_o,
    .instr_rdata_i,
    .instr_err_i,
    .data_req_o,
    .data_gnt_i,
    .data_rvalid_i,
    .data_we_o,
    .data_be_o,
    .data_addr_o,
    .data_wdata_o,
    .data_tag_o       (),
    .data_rdata_i,
    .data_tag_i       (1'b0),
    .data_err_i,
    .dummy_instr_id_o (dummy_id),
    .dummy_instr_wb_o (dummy_wb),
    .rf_raddr_a_o     (rf_ra),
    .rf_raddr_b_o     (rf_rb),
    .rf_waddr_wb_o    (rf_wa),
    .rf_we_wb_o       (rf_we),
    .rf_wdata_wb_ecc_o(rf_w),
    .rf_rdata_a_ecc_i (rf_a),
    .rf_rdata_b_ecc_i (rf_b),
    .rf_wcap_ecc_wb_o (cap_w),
    .rf_rcap_a_ecc_i  (cap_a),
    .rf_rcap_b_ecc_i  (cap_b),
    // Cache is disabled: no cache storage or scramble-key handshake is active.
    .ic_tag_req_o      (),
    .ic_tag_write_o    (),
    .ic_tag_addr_o     (),
    .ic_tag_wdata_o    (),
    .ic_tag_rdata_i    ('{default: '0}),
    .ic_data_req_o     (),
    .ic_data_write_o   (),
    .ic_data_addr_o    (),
    .ic_data_wdata_o   (),
    .ic_data_rdata_i   ('{default: '0}),
    .ic_scr_key_valid_i(1'b1),
    .ic_scr_key_req_o  (),
    // Only the machine timer interrupt is exported by this first wrapper.
    .irq_software_i        (1'b0),
    .irq_timer_i,
    .irq_external_i        (1'b0),
    .irq_fast_i            ('0),
    .irq_nm_i              (1'b0),
    .irq_pending_o         (),
    .debug_req_i           (1'b0),
    .crash_dump_o          (),
    .double_fault_seen_o   (double_fault),
    .fetch_enable_i        (ibex_pkg::IbexMuBiOn),
    .mcounteren_writable_i (ibex_pkg::IbexMuBiOff),
    .alert_minor_o         (alert_minor),
    .alert_major_internal_o(alert_internal),
    .alert_major_bus_o     (alert_bus),
    .core_busy_o           ()
  );
endmodule
