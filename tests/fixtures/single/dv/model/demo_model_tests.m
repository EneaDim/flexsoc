% Native known-answer tests with explicit stimulus and expected response.
cases = scenarios();

% Impulse response: freeze adaptation and exercise the signed Q16 tap order.
samples = [16384, 0, 0];
taps = [32768, -16384, 8192, 0, 0, 0, 0, 0];
expected = [8192; -4096; 2048];
[output, ~] = demo_model(samples, taps, false);
assert(isequal(output, expected));
fprintf('PASS %s\n', cases{1});

% Cross-language replay: preserve adaptation state across the immutable CSV.
% Each row records the input, expected output and all eight expected taps.
data = dlmread('known_vectors.csv', ',');
[output, tap_history] = demo_model(data(:, 1));
assert(size(data, 1) == 1024);
assert(isequal(output, data(:, 2)));
assert(isequal(tap_history, data(:, 3:10)));
fprintf('PASS %s\n', cases{2});
