function value = interpolate_iq(left, right, fraction)
  % Interpolate both channels at one common Q20 fraction.
  value = dsp_sat(left + dsp_round((right-left)*fraction, 20), 16);
end
