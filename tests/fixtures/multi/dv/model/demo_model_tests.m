% Independent ramp interpolation and cross-language fixed-point consistency.
cases = scenarios();

% Freeze loop correction and start at a half-sample Q20 phase.
n = (0:18)';
samples = [2*n, -4*n];
expected = [1,-2;9,-18;17,-34;25,-50;33,-66];
[y, valid] = demo_model(samples, false, 2^19);
assert(isequal(y(valid,:), expected));
fprintf('PASS %s\n', cases{1});

% The immutable vectors cover output validity, I/Q and the PI/TED state.
data = dlmread('known_vectors.csv', ',');
[y, valid, integral, error] = demo_model(data(:,1:2));
assert(size(data,1) == 1024);
assert(isequal(double(valid), data(:,3)));
assert(isequal(y, data(:,4:5)));
assert(isequal(integral, data(:,6)));
assert(isequal(error, data(:,7)));
fprintf('PASS %s\n', cases{2});
