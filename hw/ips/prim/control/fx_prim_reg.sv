// Register with explicit hardware update and software access arbitration.
// Hardware supplies the base value; software applies its access policy to it.
// For read-to-clear, sw_we_i denotes a read pulse and the read sees the value
// before clearing (including a simultaneous hardware update).
module fx_prim_reg #(
  parameter int unsigned Width = 32,
  parameter logic [Width-1:0] ResetValue = '0,
  parameter fx_prim_reg_pkg::sw_access_e SwAccess = fx_prim_reg_pkg::SwAccessRW
) (
  input  logic             clk_i,
  input  logic             rst_ni,

  input  logic             sw_we_i,
  input  logic [Width-1:0] sw_wdata_i,
  output logic [Width-1:0] sw_rdata_o,
  output logic [Width-1:0] next_data_o,

  input  logic             hw_we_i,
  input  logic [Width-1:0] hw_wdata_i,
  output logic             update_o,
  output logic [Width-1:0] q_o
);

  import fx_prim_reg_pkg::*;

  if ((Width == 0) || !(SwAccess inside {SwAccessRW, SwAccessRO, SwAccessWO,
      SwAccessW1C, SwAccessW1S, SwAccessW0C, SwAccessRC})) begin : gen_invalid
    initial $fatal(1, "fx_prim_reg: invalid width or software access policy");
  end

  logic [Width-1:0] hw_value, q_d;

  assign hw_value = hw_we_i ? hw_wdata_i : q_o;

  ///////////////////////
  // Update arbitration //
  ///////////////////////

  always_comb begin
    q_d = hw_value;
    update_o = hw_we_i;
    if (sw_we_i) begin
      unique case (SwAccess)
        SwAccessRW, SwAccessWO: begin
          q_d = sw_wdata_i;
          update_o = 1'b1;
        end
        SwAccessW1C: begin
          q_d = hw_value & ~sw_wdata_i;
          update_o = 1'b1;
        end
        SwAccessW1S: begin
          q_d = hw_value | sw_wdata_i;
          update_o = 1'b1;
        end
        SwAccessW0C: begin
          q_d = hw_value & sw_wdata_i;
          update_o = 1'b1;
        end
        SwAccessRC: begin
          q_d = '0;
          update_o = 1'b1;
        end
        default: ;  // Read-only: only hardware may update the register.
      endcase
    end
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      q_o <= ResetValue;
    end else if (update_o) begin
      q_o <= q_d;
    end
  end

  // Write-only data is not exposed through the software read view.
  assign sw_rdata_o = (SwAccess == SwAccessWO) ? '0 :
                      ((SwAccess == SwAccessRC) && sw_we_i) ? hw_value : q_o;
  assign next_data_o = q_d;

endmodule
