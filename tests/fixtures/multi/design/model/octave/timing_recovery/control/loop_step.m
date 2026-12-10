function [integral, correction] = loop_step(error, integral, enable)
  % Quantized PI controller; preserve integral when disabled.
  correction = 0;
  if enable
    integral = max(-41943, min(41943, integral+dsp_round(error,19)));
    correction = max(-209715, min(209715, integral+dsp_round(error,12)));
  end
end
