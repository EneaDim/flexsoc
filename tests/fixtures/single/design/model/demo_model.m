function [y, history] = demo_model(samples, taps, adapt)
  % Compose the default fixed-point adaptive FIR equalizer.
  if nargin < 2, taps = [65536, zeros(1,7)]; end
  if nargin < 3, adapt = true; end
  delay = zeros(1,8); gradient = zeros(1,8); power = 0;
  y = zeros(numel(samples),1); history = zeros(numel(samples),8);
  for n = 1:numel(samples)
    [y(n), delay] = fir_sample(samples(n), delay, taps);
    power = estimate_power(samples(n), power);
    if adapt && power >= 2^20
      instantaneous = cma_gradient(y(n), delay);
      gradient = filter_gradient(gradient, instantaneous);
      taps = update_coefficients(taps, gradient);
    end
    history(n,:) = taps;
  end
end
