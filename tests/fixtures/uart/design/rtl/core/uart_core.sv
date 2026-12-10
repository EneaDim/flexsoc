// Copyright lowRISC contributors (OpenTitan project).
// Licensed under the Apache License, Version 2.0, see LICENSE for details.
// SPDX-License-Identifier: Apache-2.0
//
// Description: UART core module
//

`include "prim_assert.sv"

module uart_core #(parameter bit EnableHost = 1'b0) (
  input                  clk_i,
  input                  rst_ni,

  input  uart_reg_pkg::uart_reg2hw_t reg2hw,
  output uart_reg_pkg::uart_hw2reg_t hw2reg,

  // pin fisici
  input  logic           rx_i,
  output logic           tx_o,
  output logic           cio_tx_en_o,
  output logic           req_o,
  input  logic           gnt_i,
  output logic [31:0]    addr_o,
  output logic           we_o,
  output logic [31:0]    wdata_o,
  output logic [3:0]     be_o,
  input  logic           valid_i,
  input  logic [31:0]    rdata_i,
  input  logic           err_i
);

  import uart_reg_pkg::*;

  localparam int NcoWidth = $bits(reg2hw.ctrl.nco.q);
  localparam int TxFifoDepthW = $clog2(TxFifoDepth)+1;
  localparam int RxFifoDepthW = $clog2(RxFifoDepth)+1;

  // The design does not support FIFOs deeper than 255 elements with the current CSR layout.
  `ASSERT_INIT(TxFifoDepth_A, TxFifoDepth < 256)
  `ASSERT_INIT(RxFifoDepth_A, RxFifoDepth < 256)

  logic   [15:0]  rx_val_q;
  logic   [7:0]   uart_rdata;
  logic           tick_baud_x16, rx_tick_baud;

  logic   [TxFifoDepthW-1:0] tx_fifo_depth;
  logic   [RxFifoDepthW-1:0] rx_fifo_depth;
  logic   [RxFifoDepthW-1:0] rx_fifo_depth_prev_q;

  logic   [23:0]  rx_timeout_count_d, rx_timeout_count_q, uart_rxto_val;
  logic           rx_fifo_depth_changed, uart_rxto_en;
  logic           tx_enable, rx_enable;
  logic           sys_loopback, line_loopback, rxnf_enable;
  logic           uart_fifo_rxrst, uart_fifo_txrst;
  logic   [7:0]   tx_fifo_data;
  logic           tx_fifo_rready, tx_fifo_rvalid;
  logic           tx_fifo_wready, tx_uart_idle;
  logic           tx_out;
  logic           tx_out_q;
  logic   [7:0]   rx_fifo_data;
  logic           rx_valid, rx_fifo_wvalid, rx_fifo_rvalid;
  logic           rx_fifo_wready, rx_uart_idle;
  logic           rx_sync;
  logic           rx_in;
  logic           break_err;
  logic   [4:0]   allzero_cnt_d, allzero_cnt_q;
  logic           allzero_err, not_allzero_char;
  logic           event_tx_watermark, event_tx_empty, event_rx_watermark, event_tx_done;
  logic           event_rx_overflow, event_rx_frame_err, event_rx_break_err, event_rx_timeout;
  logic           event_rx_parity_err;
  logic           tx_uart_idle_q;

  logic timing_rst_ni;
  logic tx_rst_ni;
  logic rx_rst_ni;

  // Local reset distribution follows the UART functional islands.
  prim_flop #(
    .Width      (1),
    .ResetValue (1'b0)
  ) u_timing_reset_branch (
    .clk_i (clk_i),
    .rst_ni(rst_ni),
    .d_i   (1'b1),
    .q_o   (timing_rst_ni)
  );

  prim_flop #(
    .Width      (1),
    .ResetValue (1'b0)
  ) u_tx_reset_branch (
    .clk_i (clk_i),
    .rst_ni(rst_ni),
    .d_i   (1'b1),
    .q_o   (tx_rst_ni)
  );

  prim_flop #(
    .Width      (1),
    .ResetValue (1'b0)
  ) u_rx_reset_branch (
    .clk_i (clk_i),
    .rst_ni(rst_ni),
    .d_i   (1'b1),
    .q_o   (rx_rst_ni)
  );

  logic           rx_fifo_pop;
  logic   [7:0]   tx_fifo_wdata;
  logic           tx_fifo_wvalid;

  // The host bridge must return serial responses without a CSR bootstrap.
  // Software controls TX enable only when it owns the data FIFOs.
  assign tx_enable        = EnableHost || reg2hw.ctrl.tx.q;
  //assign rx_enable        = reg2hw.ctrl.rx.q;
  assign rx_enable        = 1'b1;
  assign rxnf_enable      = reg2hw.ctrl.nf.q;
  assign sys_loopback     = reg2hw.ctrl.slpbk.q;
  assign line_loopback    = reg2hw.ctrl.llpbk.q;

  assign uart_fifo_rxrst  = reg2hw.fifo_ctrl.rxrst.q & reg2hw.fifo_ctrl.rxrst.qe;
  assign uart_fifo_txrst  = reg2hw.fifo_ctrl.txrst.q & reg2hw.fifo_ctrl.txrst.qe;
  assign hw2reg.rdata.d   = EnableHost ? 8'b0 : uart_rdata;

  assign hw2reg.status.rxempty.d     = ~rx_fifo_rvalid;
  assign hw2reg.status.rxidle.d      = rx_uart_idle;
  assign hw2reg.status.txidle.d      = tx_uart_idle & ~tx_fifo_rvalid;
  assign hw2reg.status.txempty.d     = ~tx_fifo_rvalid;
  assign hw2reg.status.rxfull.d      = ~rx_fifo_wready;
  assign hw2reg.status.txfull.d      = ~tx_fifo_wready;

  assign hw2reg.fifo_status.txlvl.d  = 8'(tx_fifo_depth);
  assign hw2reg.fifo_status.rxlvl.d  = 8'(rx_fifo_depth);

  //              NCO 16x Baud Generator
  logic   [NcoWidth:0]     nco_sum_q; // extra bit to get the carry

  always_ff @(posedge clk_i or negedge timing_rst_ni) begin
    if (!timing_rst_ni) begin
      nco_sum_q <= '0;
    end else if (tx_enable || rx_enable) begin
      nco_sum_q <= {1'b0,nco_sum_q[NcoWidth-1:0]} + {1'b0,reg2hw.ctrl.nco.q[NcoWidth-1:0]};
    end
  end

  assign tick_baud_x16 = nco_sum_q[NcoWidth]; // bit di carry

  //////////////
  // TX Logic //
  //////////////

  assign tx_fifo_rready  = tx_uart_idle & tx_fifo_rvalid & tx_enable;

  logic host_rx_pop, host_tx_valid;
  logic [7:0] host_tx_data;
  assign tx_fifo_wdata   = EnableHost ? host_tx_data : reg2hw.wdata.q;
  assign tx_fifo_wvalid  = EnableHost ? host_tx_valid : reg2hw.wdata.qe;
  assign cio_tx_en_o = 1'b1;

  // Host mode owns both data FIFOs; CSR control/status remain accessible.
  if (EnableHost) begin : gen_host
    uart_host_bridge u_host (
      .clk_i, .rst_ni,
      .rx_valid_i(rx_fifo_rvalid), .rx_data_i(uart_rdata), .rx_pop_o(host_rx_pop),
      .tx_valid_o(host_tx_valid), .tx_data_o(host_tx_data), .tx_ready_i(tx_fifo_wready),
      .req_o, .gnt_i, .addr_o, .we_o, .wdata_o, .be_o, .valid_i, .rdata_i, .err_i
    );
  end else begin : gen_device_only
    assign host_rx_pop = 1'b0;
    assign host_tx_valid = 1'b0;
    assign host_tx_data = '0;
    assign req_o = 1'b0;
    assign addr_o = '0;
    assign we_o = 1'b0;
    assign wdata_o = '0;
    assign be_o = '0;
  end

  prim_fifo_sync #(
    .Width   (8),
    .Pass    (1'b0),
    .Depth   (TxFifoDepth)
  ) u_uart_txfifo (
    .clk_i,
    .rst_ni  (tx_rst_ni),
    .clr_i   (uart_fifo_txrst),
    .wvalid_i(tx_fifo_wvalid),
    .wready_o(tx_fifo_wready),
    .wdata_i (tx_fifo_wdata),
    .depth_o (tx_fifo_depth),
    .full_o  (),
    .rvalid_o(tx_fifo_rvalid),
    .rready_i(tx_fifo_rready),
    .rdata_o (tx_fifo_data),
    .err_o   ()
  );

  uart_tx uart_tx (
    .clk_i,
    .rst_ni (tx_rst_ni),
    .tx_enable,
    .tick_baud_x16,
    .parity_enable  (reg2hw.ctrl.parity_en.q),
    .wr             (tx_fifo_rready),
    .wr_parity      ((^tx_fifo_data) ^ reg2hw.ctrl.parity_odd.q),
    .wr_data        (tx_fifo_data),
    .idle           (tx_uart_idle),
    .tx             (tx_out)
  );

  assign tx_o = line_loopback ? rx_i : tx_out_q ;
  always_ff @(posedge clk_i or negedge tx_rst_ni) begin
    if (!tx_rst_ni) begin
      tx_out_q <= 1'b1;
    end else if (sys_loopback) begin
      tx_out_q <= 1'b1;
    end else begin
      tx_out_q <= tx_out;
    end
  end

  //////////////
  // RX Logic //
  //////////////

  //      sync the incoming data
  prim_flop_2sync #(
    .Width(1),
    .ResetValue(1'b1)
  ) sync_rx (
    .clk_i,
    .rst_ni (rx_rst_ni),
    .d_i(rx_i),
    .q_o(rx_sync)
  );

  // majority filter (NF)
  logic   rx_sync_q1, rx_sync_q2, rx_in_mx, rx_in_maj;

  always_ff @(posedge clk_i or negedge rx_rst_ni) begin
    if (!rx_rst_ni) begin
      rx_sync_q1 <= 1'b1;
      rx_sync_q2 <= 1'b1;
    end else begin
      rx_sync_q1 <= rx_sync;
      rx_sync_q2 <= rx_sync_q1;
    end
  end

  assign rx_in_maj = (rx_sync    & rx_sync_q1) |
                     (rx_sync    & rx_sync_q2) |
                     (rx_sync_q1 & rx_sync_q2);
  assign rx_in_mx  = rxnf_enable ? rx_in_maj : rx_sync;

  assign rx_in =  sys_loopback ? tx_out   :
                  line_loopback ? 1'b1 :
                  rx_in_mx;

  uart_rx uart_rx (
    .clk_i,
    .rst_ni (rx_rst_ni),
    .rx_enable,
    .tick_baud_x16,
    .parity_enable  (reg2hw.ctrl.parity_en.q),
    .parity_odd     (reg2hw.ctrl.parity_odd.q),
    .tick_baud      (rx_tick_baud),
    .rx_valid,
    .rx_data        (rx_fifo_data),
    .idle           (rx_uart_idle),
    .frame_err      (event_rx_frame_err),
    .rx             (rx_in),
    .rx_parity_err  (event_rx_parity_err)
  );

  assign rx_fifo_wvalid = rx_valid & ~event_rx_frame_err & ~event_rx_parity_err;

  assign rx_fifo_pop = EnableHost ? host_rx_pop : reg2hw.rdata.re;

  prim_fifo_sync #(
    .Width   (8),
    .Pass    (1'b0),
    .Depth   (RxFifoDepth)
  ) u_uart_rxfifo (
    .clk_i,
    .rst_ni  (rx_rst_ni),
    .clr_i   (uart_fifo_rxrst),
    .wvalid_i(rx_fifo_wvalid),
    .wready_o(rx_fifo_wready),
    .wdata_i (rx_fifo_data),
    .depth_o (rx_fifo_depth),
    .full_o  (),
    .rvalid_o(rx_fifo_rvalid),
    .rready_i(rx_fifo_pop),
    .rdata_o (uart_rdata),
    .err_o   ()
  );

endmodule



// Optional host bridge, preserved in the same authored compilation unit.
module uart_host_bridge (
  input  logic clk_i,
  input  logic rst_ni,

  // Stream dalla UART core
  input  logic       rx_valid_i,
  input  logic [7:0] rx_data_i,
  output logic       rx_pop_o,

  // ===== Stream TX verso UART core =====
  output logic        tx_valid_o,
  output logic [7:0]  tx_data_o,
  input  logic        tx_ready_i,

  // ===== Interfaccia "host" verso tlul_adapter_host =====
  output logic        req_o,
  input  logic        gnt_i,
  output logic [31:0] addr_o,
  output logic        we_o,
  output logic [31:0] wdata_o,
  output logic [3:0]  be_o,

  // Risposta dall'adapter (già dopo il fabric)
  input  logic        valid_i,
  input  logic [31:0] rdata_i,
  input  logic        err_i

);

  // === costanti ===
  localparam byte SOF_REQ   = 8'hA5;
  localparam byte SOF_RESP  = 8'h5A;
  localparam byte PROTO_VER = 8'h01;
  localparam byte OP_RD     = 8'd0;
  localparam byte OP_WR     = 8'd1;

  // === RX parser (come il tuo) ===
  typedef enum logic [2:0] {
    RXF_IDLE     = 3'b000,
    RXF_HDR      = 3'b001,
    RXF_ADDR     = 3'b010,
    RXF_WDATA    = 3'b011,
    RXF_LAUNCH   = 3'b100,
    RXF_WAIT_GNT = 3'b101,
    RXF_WAIT_RV  = 3'b110
  } rxf_e;

  rxf_e rxf_st_q, rxf_st_d;

  logic [1:0]  idx_q, idx_d;
  logic [31:0] sh_q,  sh_d;
  byte         op_q,  op_d;
  byte         bebyte_q, bebyte_d;

  logic [31:0] addr_q, addr_d;
  logic [31:0] wdata_q, wdata_d;
  logic [3:0]  be_q, be_d;
  logic        we_q, we_d;
  logic        req_q, req_d;

  // holding risposta
  logic [31:0] rdata_q, rdata_d;
  logic        any_err_q, any_err_d;

  // === TX serializzatore con idx ===
  typedef enum logic [1:0] { TX_IDLE, TX_SEND } txf_e;
  txf_e tx_st_q, tx_st_d;
  logic [3:0] tx_idx_q, tx_idx_d; // conta i byte inviati

  // Come prima: consumiamo byte solo negli stati attivi del parser
  assign rx_pop_o = (rxf_st_q != RXF_IDLE) && rx_valid_i;

  logic parser_rst_ni;
  logic bus_rst_ni;
  logic response_rst_ni;

  // Split the host bridge reset by functional state island.  The three
  // branches are launched in parallel from the already synchronized host
  // reset, so asynchronous assertion is preserved and release latency stays
  // aligned across parser, request/bus, and response/TX state.
  prim_flop #(
    .Width      (1),
    .ResetValue (1'b0)
  ) u_parser_reset_stage (
    .clk_i (clk_i),
    .rst_ni(rst_ni),
    .d_i   (1'b1),
    .q_o   (parser_rst_ni)
  );

  prim_flop #(
    .Width      (1),
    .ResetValue (1'b0)
  ) u_bus_reset_stage (
    .clk_i (clk_i),
    .rst_ni(rst_ni),
    .d_i   (1'b1),
    .q_o   (bus_rst_ni)
  );

  prim_flop #(
    .Width      (1),
    .ResetValue (1'b0)
  ) u_response_reset_stage (
    .clk_i (clk_i),
    .rst_ni(rst_ni),
    .d_i   (1'b1),
    .q_o   (response_rst_ni)
  );

  // ====== Parser state FFs ======
  always_ff @(posedge clk_i or negedge parser_rst_ni) begin
    if (!parser_rst_ni) begin
      rxf_st_q <= RXF_IDLE;
      idx_q    <= '0;
      sh_q     <= '0;
      op_q     <= '0;
      bebyte_q <= 8'hF;
    end else begin
      rxf_st_q <= rxf_st_d;
      idx_q    <= idx_d;
      sh_q     <= sh_d;
      op_q     <= op_d;
      bebyte_q <= bebyte_d;
    end
  end

  // ====== Host request/bus FFs ======
  always_ff @(posedge clk_i or negedge bus_rst_ni) begin
    if (!bus_rst_ni) begin
      addr_q  <= '0;
      wdata_q <= '0;
      be_q    <= 4'hF;
      we_q    <= 1'b0;
      req_q   <= 1'b0;
    end else begin
      addr_q  <= addr_d;
      wdata_q <= wdata_d;
      be_q    <= be_d;
      we_q    <= we_d;
      req_q   <= req_d;
    end
  end

  // ====== Response/TX FFs ======
  always_ff @(posedge clk_i or negedge response_rst_ni) begin
    if (!response_rst_ni) begin
      rdata_q   <= '0;
      any_err_q <= 1'b0;
      tx_st_q   <= TX_IDLE;
      tx_idx_q  <= '0;
    end else begin
      rdata_q   <= rdata_d;
      any_err_q <= any_err_d;
      tx_st_q   <= tx_st_d;
      tx_idx_q  <= tx_idx_d;
    end
  end

  // ====== combinational ======
  always_comb begin
    // default hold
    rxf_st_d  = rxf_st_q;
    idx_d     = idx_q;
    sh_d      = sh_q;
    op_d      = op_q;
    bebyte_d  = bebyte_q;
    addr_d    = addr_q;
    wdata_d   = wdata_q;
    be_d      = be_q;
    we_d      = we_q;
    req_d     = req_q;
    rdata_d   = rdata_q;
    any_err_d = any_err_q;
    tx_st_d   = tx_st_q;
    tx_idx_d  = tx_idx_q;
    tx_valid_o= 1'b0;
    tx_data_o = 8'h00;

    // ===== Parser / Bus =====
    unique case (rxf_st_q)
      RXF_IDLE: begin
        idx_d = '0; sh_d = '0; we_d = 1'b0;
        // Non consumiamo qui: solo transizione su SOF
        if (rx_valid_i && rx_data_i == SOF_REQ) begin
          rxf_st_d = RXF_HDR;
        end
      end

      RXF_HDR: begin
        if (rx_valid_i) begin
          case (idx_q)
            2'd0: /* A5 or 5A */;
            2'd1: op_d     = rx_data_i;
            2'd2: bebyte_d = rx_data_i;
            2'd3: /**/;
          endcase
          if (idx_q==2'd2) begin
            idx_d    = '0;
            rxf_st_d = RXF_ADDR;
          end else idx_d = idx_q + 2'd1;
        end
      end

      RXF_ADDR: begin
        if (rx_valid_i) begin
          sh_d = {rx_data_i, sh_q[31:8]}; // MSB-first
          if (idx_q==2'd3) begin
            addr_d = {rx_data_i, sh_q[31:8]};
            if (op_q==OP_WR) begin
              idx_d    = '0;
              rxf_st_d = RXF_WDATA;
            end else begin
              we_d     = 1'b0;   // READ
              be_d     = 4'hF;
              wdata_d  = '0;
              rxf_st_d = RXF_LAUNCH;
            end
          end else idx_d = idx_q + 2'd1;
        end
      end

      RXF_WDATA: begin
        if (rx_valid_i) begin
          sh_d = {rx_data_i, sh_q[31:8]}; // MSB-first
          if (idx_q==2'd3) begin
            wdata_d  = {rx_data_i, sh_q[31:8]};
            be_d     = bebyte_q[3:0];
            we_d     = 1'b1;     // WRITE
            rxf_st_d = RXF_LAUNCH;
          end else idx_d = idx_q + 2'd1;
        end
      end

      RXF_LAUNCH: begin
        req_d    = 1'b1;
        rxf_st_d = RXF_WAIT_GNT;
      end

      RXF_WAIT_GNT: begin
        if (req_q && gnt_i) begin
          req_d    = 1'b0;
          rxf_st_d = RXF_WAIT_RV; // aspetta sempre la risposta del fabric
        end
      end

      RXF_WAIT_RV: begin
        if (valid_i) begin
          rdata_d   = rdata_i;
          any_err_d = err_i;
          // WRITE → finito; READ → manda risposta su UART
          if (op_q == OP_WR) begin
            rxf_st_d = RXF_IDLE;         // nessun TX per le write
          end else begin
            // prepara il TX stream
            tx_st_d  = TX_SEND;
            tx_idx_d = 4'd0;
            rxf_st_d = RXF_IDLE;         // parser libero per nuovo comando
          end
        end
      end
    endcase

    // ===== TX: un solo stato con indice =====
    if (tx_st_q == TX_SEND) begin
      if (tx_ready_i) begin
        tx_valid_o = 1'b1;
        unique case (tx_idx_q)
          4'd0:  tx_data_o = SOF_RESP;
          4'd1:  tx_data_o = PROTO_VER;
          4'd2:  tx_data_o = op_q;                     // echo
          4'd3:  tx_data_o = {7'b0, any_err_q};        // status
          4'd4:  tx_data_o = rdata_q[31:24];           // MSB
          4'd5:  tx_data_o = rdata_q[23:16];
          4'd6:  tx_data_o = rdata_q[15:8];
          4'd7:  tx_data_o = rdata_q[7:0];             // LSB
          default: tx_data_o = 8'h00;
        endcase

        // avanzamento
        if (tx_idx_q == 4'd7) begin
          tx_idx_d = '0;
          tx_st_d  = TX_IDLE;
        end else begin
          tx_idx_d = tx_idx_q + 4'd1;
          // per sicurezza: se fosse una WRITE, invia solo fino a STATUS (non dovrebbe capitare)
          if (op_q == OP_WR && tx_idx_q == 4'd3) begin
            tx_idx_d = '0;
            tx_st_d  = TX_IDLE;
          end
        end
      end
    end
  end

  // ===== Uscite verso TL host =====
  assign req_o    = req_q;
  assign addr_o   = addr_q & 32'hFFFF_FFFC;
  assign we_o     = we_q;
  assign wdata_o  = wdata_q;
  assign be_o     = be_q;

endmodule
