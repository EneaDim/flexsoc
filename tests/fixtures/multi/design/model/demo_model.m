function [output, valid, frequency, errors] = demo_model(samples, enable, phase)
  % Complex timing recovery composition. Columns are signed integer I and Q.
  if nargin < 2, enable = true; end
  if nargin < 3, phase = 0; end
  unit = 2^20; next_symbol = phase; midpoint_due = false;
  previous = [0,0]; middle = [0,0]; have_previous = false;
  integral = 0; error = 0; count = size(samples,1);
  output = zeros(count,2); valid = false(count,1);
  frequency = zeros(count,1); errors = zeros(count,1);
  next_midpoint = 0;
  for n = 2:count
    base = (n-2)*unit; upper = (n-1)*unit;
    if midpoint_due, target=next_midpoint; else, target=next_symbol; end
    if target >= base && target < upper
      v = interpolate_iq(samples(n-1,:), samples(n,:), target-base);
      if midpoint_due
        middle = v; midpoint_due = false;
      else
        if have_previous, error=gardner_error(previous, v, middle); end
        [integral, correction] = loop_step(error, integral, enable);
        output(n,:)=v; valid(n)=true; previous=v; have_previous=true;
        [next_symbol, next_midpoint] = next_positions(target, correction);
        midpoint_due=true;
      end
    end
    frequency(n)=integral;errors(n)=error;
  end
end
