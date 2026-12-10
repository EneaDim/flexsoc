function taps = update_coefficients(previous, gradient)
  % Commit a saturated Q16 tap bank.
  taps = dsp_sat(previous + dsp_round(gradient, 17), 18);
end
