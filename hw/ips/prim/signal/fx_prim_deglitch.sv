// Change the filtered output only after StableCycles consecutive samples
// disagree with it. Disable pauses the filter and clears the sample count.
module fx_prim_deglitch #(
  parameter bit AsyncOn = 1'b0,
  parameter int unsigned StableCycles = 4,
  localparam int unsigned CountWidth = (StableCycles > 1) ? $clog2(StableCycles) : 1
) (
  input  logic clk_i,
  input  logic rst_ni,
  input  logic en_i,
  input  logic d_i,
  output logic q_o
);

  if (StableCycles == 0) begin : gen_invalid
    initial $fatal(1, "fx_prim_deglitch: StableCycles must be positive");
  end

  logic sample;
  logic [CountWidth-1:0] count_q;

  if (AsyncOn) begin : gen_async
    fx_prim_ff_2sync u_sync (
      .clk_i,
      .rst_ni,
      .d_i,
      .q_o(sample)
    );
  end else begin : gen_sync
    assign sample = d_i;
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      count_q <= '0;
      q_o     <= 1'b0;
    end else if (!en_i || (sample == q_o)) begin
      count_q <= '0;
    end else if (count_q == CountWidth'(StableCycles - 1)) begin
      count_q <= '0;
      q_o     <= sample;
    end else begin
      count_q <= count_q + 1'b1;
    end
  end

endmodule
