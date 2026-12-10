function [symbol, midpoint] = next_positions(target, correction)
  % Advance the NCO and floor the midpoint to the Q20 grid.
  symbol = target + 4*2^20 + correction;
  midpoint = floor((target+symbol)/2);
end
