function gradient = filter_gradient(previous, instantaneous)
  % Apply the gradient IIR to every coefficient.
  gradient = previous + dsp_round(instantaneous - previous, 2);
end
