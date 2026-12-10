function [result, delay] = fir_sample(sample, delay, taps)
  % Shift the history and filter using the previous coefficient bank.
  delay = [sample, delay(1:end-1)];
  result = dsp_sat(dsp_round(sum(taps .* delay), 16), 16);
end
