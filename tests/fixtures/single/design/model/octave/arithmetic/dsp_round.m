function result = dsp_round(value, shift)
  % Exact integer-valued double arithmetic for the bounded default formats.
  divisor = 2.^shift;
  q = floor(value ./ divisor);
  r = value - q .* divisor;
  result = q + (r > divisor/2 | (r == divisor/2 & mod(q,2) ~= 0));
  if shift == 0, result = value; end
end
