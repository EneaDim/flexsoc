// Directed native tests for the elementary FlexSoC arithmetic, control,
// sequential, clock and signal-processing primitives.
module basic_tb;
  import fx_prim_reg_pkg::*;

  logic clk = 1'b0;
  always #5 clk = !clk;
  logic rst_n;

  logic [7:0] binary, gray, roundtrip;
  logic [3:0] leading, trailing;
  logic leading_empty, trailing_empty;
  fx_prim_bin2gray u_gray (.binary_i(binary), .gray_o(gray));
  fx_prim_gray2bin u_binary (.gray_i(gray), .binary_o(roundtrip));
  fx_prim_lzc u_leading (.in_i(binary), .count_o(leading), .empty_o(leading_empty));
  fx_prim_lzc #(.Leading(1'b0)) u_trailing (
    .in_i(binary), .count_o(trailing), .empty_o(trailing_empty)
  );

  logic [3:0] set_bits, reset_bits, ff_data, ff_out, sr_out, shift_out;
  logic shift_enable, serial, serial_out, single_bit_out, single_serial;
  fx_prim_ff #(.Width(4)) u_ff (
    .clk_i(clk), .rst_ni(rst_n), .d_i(ff_data), .q_o(ff_out)
  );
  fx_prim_ff_sr #(.Width(4)) u_sr (
    .clk_i(clk), .rst_ni(rst_n), .set_i(set_bits), .rst_i(reset_bits), .q_o(sr_out)
  );
  fx_prim_shreg #(.Width(4)) u_shift (
    .clk_i(clk), .rst_ni(rst_n), .en_i(shift_enable), .serial_i(serial),
    .pdata_o(shift_out), .serial_o(serial_out)
  );
  fx_prim_shreg #(.Width(1)) u_shift_single (
    .clk_i(clk), .rst_ni(rst_n), .en_i(shift_enable), .serial_i(serial),
    .pdata_o(single_bit_out), .serial_o(single_serial)
  );

  logic count_en, count_clr, count_up, count_tc;
  logic [3:0] count_step, count_value;
  fx_prim_counter #(.ResetValue(4'd3)) u_count (
    .clk_i(clk), .rst_ni(rst_n), .en_i(count_en), .clr_i(count_clr),
    .up_down_i(count_up), .step_i(count_step), .tc_val_i(4'hf),
    .val_o(count_value), .tc_o(count_tc)
  );

  logic filter_en, filter_in, filter_out, rise, fall, sync_out;
  fx_prim_deglitch #(.StableCycles(2)) u_filter (
    .clk_i(clk), .rst_ni(rst_n), .en_i(filter_en), .d_i(filter_in), .q_o(filter_out)
  );
  fx_prim_edge_detect u_edge (
    .clk_i(clk), .rst_ni(rst_n), .en_i(filter_en), .serial_i(filter_in),
    .r_edge_o(rise), .f_edge_o(fall)
  );
  fx_prim_ff_2sync u_sync (
    .clk_i(clk), .rst_ni(rst_n), .d_i(filter_in), .q_o(sync_out)
  );

  logic div_enable, div_test, div_out;
  logic gate_clk, gate_en, gate_test, gate_out;
  fx_prim_clk_div #(.Ratio(3)) u_div (
    .clk_i(clk), .rst_ni(rst_n), .testmode_i(div_test), .en_i(div_enable), .clk_o(div_out)
  );
  fx_prim_clk_gate u_gate (
    .clk_i(gate_clk), .en_i(gate_en), .test_en_i(gate_test), .clk_o(gate_out)
  );

  logic rr_flush, rr_enable, rr_valid;
  logic [2:0] request, ack;
  logic [1:0] rr_index;
  fx_prim_rrarbiter #(.NumReq(3), .LockIn(1'b1)) u_arbiter (
    .clk_i(clk), .rst_ni(rst_n), .flush_i(rr_flush), .en_i(rr_enable),
    .req_i(request), .ack_o(ack), .vld_o(rr_valid), .idx_o(rr_index)
  );

  logic sw_write, hw_write;
  logic [7:0] sw_data, hw_data;
  logic [6:0][7:0] register_data, register_view, register_next;
  logic [6:0] register_update;
  for (genvar policy = 0; policy < 7; policy++) begin : gen_register
    fx_prim_reg #(
      .Width     (8),
      .ResetValue(8'h5a),
      .SwAccess  (sw_access_e'(policy))
    ) u_reg (
      .clk_i      (clk),
      .rst_ni     (rst_n),
      .sw_we_i    (sw_write),
      .sw_wdata_i (sw_data),
      .sw_rdata_o (register_view[policy]),
      .next_data_o(register_next[policy]),
      .hw_we_i    (hw_write),
      .hw_wdata_i (hw_data),
      .update_o   (register_update[policy]),
      .q_o        (register_data[policy])
    );
  end

  task automatic tick();
    @(posedge clk);
    #1;
  endtask

  initial begin
    rst_n = 1'b0;
    binary = '0;
    set_bits = '0;
    reset_bits = '0;
    ff_data = '0;
    shift_enable = 1'b0;
    serial = 1'b0;
    count_en = 1'b0;
    count_clr = 1'b0;
    count_up = 1'b1;
    count_step = '0;
    filter_en = 1'b1;
    filter_in = 1'b0;
    div_enable = 1'b0;
    div_test = 1'b0;
    gate_clk = 1'b0;
    gate_en = 1'b0;
    gate_test = 1'b0;
    rr_flush = 1'b0;
    rr_enable = 1'b0;
    request = '0;
    sw_write = 1'b0;
    hw_write = 1'b0;
    sw_data = '0;
    hw_data = '0;
    repeat (2) tick();
    assert (count_value == 4'd3 && sr_out == '0 && shift_out == '0)
      else $fatal(1, "reset state");
    rst_n = 1'b1;

    // Arithmetic conversions, including all-zero and end-bit cases.
    for (int unsigned value = 0; value < 256; value++) begin
      binary = 8'(value);
      #1;
      assert (roundtrip == binary && gray == (binary ^ (binary >> 1)))
        else $fatal(1, "Gray conversion");
    end
    binary = 8'b0010_1000;
    #1;
    assert (leading == 4'd2 && trailing == 4'd3 && !leading_empty && !trailing_empty)
      else $fatal(1, "zero counter direction");
    binary = '0;
    #1;
    assert (leading == 4'd8 && trailing == 4'd8 && leading_empty && trailing_empty)
      else $fatal(1, "zero counter empty result");
    @(negedge clk);

    // FF, bitwise set/reset, one-bit and four-bit shifts, saturating count.
    ff_data = 4'ha;
    set_bits = 4'b1011;
    reset_bits = 4'b0010;
    shift_enable = 1'b1;
    serial = 1'b1;
    count_en = 1'b1;
    count_step = 4'd14;
    tick();
    assert (ff_out == 4'ha && sr_out == 4'b1001 && count_value == 4'hf && count_tc)
      else $fatal(1, "flip-flop or counter");
    assert (shift_out == 4'b0001 && !serial_out && single_bit_out && single_serial)
      else $fatal(1, "shift register width");
    set_bits = '0;
    reset_bits = '0;
    count_up = 1'b0;
    count_step = 4'd15;
    serial = 1'b0;
    tick();
    assert (sr_out == 4'b1001 && count_value == '0 && shift_out == 4'b0010)
      else $fatal(1, "SR hold, downward count or shift");
    tick();
    assert (count_value == '0) else $fatal(1, "counter underflow");
    count_en = 1'b0;
    count_clr = 1'b1;
    tick();
    count_clr = 1'b0;
    shift_enable = 1'b0;

    // Filter requires consecutive samples; synchronizer has two edges of latency.
    filter_in = 1'b1;
    #1;
    assert (rise && !fall) else $fatal(1, "rising edge");
    tick();
    assert (!filter_out && !sync_out) else $fatal(1, "premature filter/synchronizer");
    filter_in = 1'b0;
    #1;
    assert (fall) else $fatal(1, "falling edge");
    tick();
    assert (!filter_out && sync_out) else $fatal(1, "glitch rejection or sync timing");
    filter_in = 1'b1;
    tick();
    assert (!filter_out) else $fatal(1, "premature filter transition");
    tick();
    assert (filter_out && sync_out) else $fatal(1, "filter did not accept stable input");
    filter_in = 1'b0;
    tick();
    assert (filter_out) else $fatal(1, "filter did not hold output");
    tick();
    assert (!filter_out) else $fatal(1, "filter falling transition");

    // Divider counts enabled edges only; the gate must not truncate a high pulse.
    div_enable = 1'b1;
    tick();
    assert (!div_out) else $fatal(1, "divider early pulse 1");
    tick();
    assert (!div_out) else $fatal(1, "divider early pulse 2");
    tick();
    assert (div_out) else $fatal(1, "divider missing pulse");
    div_enable = 1'b0;
    tick();
    assert (!div_out) else $fatal(1, "disabled divider");
    gate_en = 1'b1;
    #1;
    gate_clk = 1'b1;
    #1;
    assert (gate_out) else $fatal(1, "gate disabled enabled clock");
    gate_en = 1'b0;
    #1;
    assert (gate_out) else $fatal(1, "gate truncated high pulse");
    gate_clk = 1'b0;
    #1;
    gate_clk = 1'b1;
    #1;
    assert (!gate_out) else $fatal(1, "gate failed to close");
    gate_clk = 1'b0;
    gate_test = 1'b1;
    #1;
    gate_clk = 1'b1;
    #1;
    assert (gate_out) else $fatal(1, "test clock enable");
    @(negedge clk);

    // Three requesters, round-robin fairness, lock across disabled cycles.
    request = '1;
    rr_enable = 1'b1;
    for (int unsigned i = 0; i < 6; i++) begin
      #1;
      assert (rr_valid && (rr_index == 2'(i % 3)) && (ack == (3'b001 << (i % 3))))
        else $fatal(1, "round robin fairness");
      tick();
    end
    rr_enable = 1'b0;
    request = 3'b100;
    tick();
    request = 3'b101;
    #1;
    assert (!rr_valid && ack == '0 && rr_index == 2'd2)
      else $fatal(1, "arbiter lock or disabled grant");
    rr_enable = 1'b1;
    #1;
    assert (ack == 3'b100) else $fatal(1, "arbiter lost lock");
    tick();
    rr_flush = 1'b1;
    tick();
    rr_flush = 1'b0;
    rr_enable = 1'b0;

    // Collision between hardware data and all seven software access policies.
    sw_data = 8'h0f;
    hw_data = 8'h33;
    sw_write = 1'b1;
    hw_write = 1'b1;
    #1;
    assert (register_view[SwAccessRC] == 8'h33 && register_view[SwAccessWO] == '0)
      else $fatal(1, "register read view");
    assert (register_update == '1 && register_next[SwAccessW1C] == 8'h30)
      else $fatal(1, "register arbitration");
    tick();
    assert (register_data[SwAccessRW] == 8'h0f && register_data[SwAccessRO] == 8'h33 &&
            register_data[SwAccessWO] == 8'h0f && register_data[SwAccessW1C] == 8'h30 &&
            register_data[SwAccessW1S] == 8'h3f && register_data[SwAccessW0C] == 8'h03 &&
            register_data[SwAccessRC] == '0)
      else $fatal(1, "register policy result");
    sw_write = 1'b0;
    hw_write = 1'b0;
    tick();
    assert (register_data[SwAccessW1C] == 8'h30) else $fatal(1, "register retention");
    $display("PRIMITIVE_BASIC_PASS");
    $finish;
  end

  initial begin
    #10000;
    $fatal(1, "basic primitive test timed out");
  end
endmodule
