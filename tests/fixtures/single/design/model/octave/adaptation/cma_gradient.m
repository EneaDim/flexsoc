function gradient = cma_gradient(result, delay)
  % Constant modulus error in Q15, gradient in Q30.
  error = dsp_round(result * (2^28 - result^2), 30);
  gradient = error * delay;
end
