% Independent impulse test and cross-language fixed-point consistency.
cases = scenarios();
[y,~] = demo_model([16384,0,0],[32768,-16384,8192,0,0,0,0,0],false);
assert(isequal(y,[8192;-4096;2048]));
fprintf('PASS %s\n',cases{1});
data=dlmread('known_vectors.csv',',');
[y,h]=demo_model(data(:,1));
assert(size(data,1)==1024 && isequal(y,data(:,2)) && isequal(h,data(:,3:10)));
fprintf('PASS %s\n',cases{2});
