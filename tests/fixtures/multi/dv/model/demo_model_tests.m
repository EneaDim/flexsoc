% Independent ramp interpolation and cross-language fixed-point consistency.
cases=scenarios();
n=(0:18)';[y,v]=demo_model([2*n,-4*n],false,2^19);
assert(isequal(y(v,:),[1,-2;9,-18;17,-34;25,-50;33,-66]));
fprintf('PASS %s\n',cases{1});
data=dlmread('known_vectors.csv',',');
[y,v,f,e]=demo_model(data(:,1:2));
assert(size(data,1)==1024 && isequal(double(v),data(:,3)) && isequal(y,data(:,4:5)) && isequal(f,data(:,6)) && isequal(e,data(:,7)));
fprintf('PASS %s\n',cases{2});
