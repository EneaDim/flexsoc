function power = estimate_power(sample, previous)
  % First-order power estimate in Q30.
  power = previous + dsp_round(sample * sample - previous, 4);
end
