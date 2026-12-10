// Round-robin arbiter. The first requester after the last accepted one wins.
// With LockIn, preserve a pending selection during backpressure as long as
// that requester remains asserted. A withdrawn request is never acknowledged.
module fx_prim_rrarbiter #(
  parameter int unsigned NumReq = 4,
  parameter bit LockIn = 1'b0,
  localparam int unsigned IndexWidth = (NumReq > 1) ? $clog2(NumReq) : 1
) (
  input  logic                  clk_i,
  input  logic                  rst_ni,
  input  logic                  flush_i,
  input  logic                  en_i,
  input  logic [NumReq-1:0]    req_i,
  output logic [NumReq-1:0]    ack_o,
  output logic                  vld_o,
  output logic [IndexWidth-1:0] idx_o
);

  if (NumReq == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_rrarbiter: NumReq must be positive");
  end

  logic [IndexWidth-1:0] next_q, locked_idx_q;
  logic locked_q, found;

  // A bounded scan handles one requester and non-power-of-two request counts.
  always_comb begin
    idx_o = '0;
    found = 1'b0;
    if (LockIn && locked_q && req_i[locked_idx_q]) begin
      idx_o = locked_idx_q;
      found = 1'b1;
    end
    for (int unsigned offset = 0; offset < NumReq; offset++) begin
      int unsigned candidate;
      candidate = 32'(next_q) + offset;
      if (candidate >= NumReq) begin
        candidate = candidate - NumReq;
      end
      if (!found && req_i[candidate]) begin
        idx_o = IndexWidth'(candidate);
        found = 1'b1;
      end
    end

    vld_o = rst_ni && !flush_i && found && en_i;
    ack_o = '0;
    if (vld_o) begin
      ack_o[idx_o] = 1'b1;
    end
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      next_q       <= '0;
      locked_q     <= 1'b0;
      locked_idx_q <= '0;
    end else if (flush_i) begin
      next_q       <= '0;
      locked_q     <= 1'b0;
      locked_idx_q <= '0;
    end else begin
      if (vld_o) begin
        next_q <= (idx_o == IndexWidth'(NumReq - 1)) ? '0 : idx_o + 1'b1;
      end
      locked_q <= LockIn && found && !en_i;
      if (LockIn && found && !en_i) begin
        locked_idx_q <= idx_o;
      end
    end
  end

endmodule
