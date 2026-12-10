function result = dsp_sat(value, width)
  % Saturate signed integer codes without changing their fractional scale.
  result = min(2^(width-1)-1, max(-2^(width-1), value));
end
