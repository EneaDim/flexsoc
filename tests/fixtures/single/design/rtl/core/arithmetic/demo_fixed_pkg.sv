// Signed fixed-point primitives shared by the equalizer datapath.
package demo_fixed_pkg;
  typedef logic signed [63:0] wide_t;

  // Arithmetic floor quotient and nonnegative remainder implement ties-to-even,
  // including negative halfway cases. Supported shifts are bounded by the core.
  function automatic wide_t rne(input wide_t value, input int shift);
    wide_t quotient, remainder, half;
    if (shift <= 0) begin
      return value <<< (-shift);
    end
    quotient = value >>> shift;
    remainder = value - (quotient <<< shift);
    half = 64'sd1 <<< (shift - 1);
    return quotient + wide_t'(remainder > half || (remainder == half && quotient[0]));
  endfunction

  function automatic wide_t sat(input wide_t value, input int width);
    wide_t low, high;
    low = -(64'sd1 <<< (width - 1));
    high = (64'sd1 <<< (width - 1)) - 1;
    return value < low ? low : (value > high ? high : value);
  endfunction
endpackage : demo_fixed_pkg
