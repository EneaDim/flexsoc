# Independent model verification knowledge

## Observable acceptance

Map each planned objective to a stable case and an independent expected
observation. Use analytically derived known answers, authoritative vectors,
mathematical identities or separately justified references. A comparison of
two implementations that share an error is not independent proof. Do not
calculate the expected answer using the function under test. Missing Spec or
Testplan does not block MTest; identify the resulting traceability gap.

Choose nominal, boundary, exceptional and state-sequence cases, including
reset, legal/illegal modes and relevant combinations. For fixed-point
verification compare exact integer codes where required; include extremes,
rounding ties, overflow and intermediate precision. For floating-point
comparison select justified absolute/relative tolerances and explicit behavior
near zero, NaN and infinity. For stochastic tests record distributions,
seed, sample size, confidence or error criteria as appropriate; a single
passing seed does not prove all inputs. Characterization plots are not
acceptance criteria unless connected to explicit numerical assertions. Do
not tune thresholds after seeing results merely to obtain a PASS.

## Native execution and results

Use the conventional `<name>_model_tests.py`, `.c` or `.m` entry point under
`dv/model/`; helpers, scenarios, data and build files are optional and freely
organized. Python uses pytest and its native JUnit report. C may use the
standard GCC build or an authored Makefile producing `MODEL_TEST_BINARY`.
GNU Octave is the standard native interpreter for `.m` verification. MATLAB
is an optional application backend sharing the same authored scaffolds; it is
not required for the regression. C and .m tests publish `PASS`, `FAILED`, or `NOT_RUN` followed
by stable case IDs through the existing stdout contract. A zero exit without
observed cases is not verification. Multiple runner cases use runner prefixes.
Use `FLEXSOC_MODEL_ARTIFACTS` to write logs, vectors or metrics for the native
execution; do not write generated files into authored inputs. Do not fabricate
JUnit, case outcomes, data or plots when a runner is unavailable.

## Evidence and engineering judgment

Acceptance (`dv/model/accepted`) and the last execution (`dv/model`) are
separate. Accepting new tests does not update the earlier result. Changes to
authored model/test dependencies make the affected execution stale. Inspect
failure logs and the actual expected/observed values; report missing tools,
failed checks, timeout and no-run separately from Evidence integrity. A
functional model PASS does not establish RTL equivalence, timing, protocol
correctness or qualification. Cocotb controls an RTL simulator; use a model
as the independent oracle rather than treating the RTL as its own reference.

## Portable verification vectors

Export validated integer codes only after independent checks, with explicit
width, signedness, scenario identity, seed and numerical configuration. A
JSON export alone is not evidence; the real MTest case and sealed closure
must pass. RTL and GLS may consume the exact same vector, with separate
hardware-specific control and protocol checks. See [Model Tests](../../../../../docs/reference/03_model_and_model_tests.md).

## References

- [OpenTitan DV methodology](https://opentitan.org/book/doc/contributing/dv/methodology/index.html): independent checking and coverage planning.
- [pytest output](https://docs.pytest.org/en/latest/how-to/output.html): native testcase reports.
- [MathWorks quantization](https://www.mathworks.com/help/fixedpoint/quantization.html): rounding and overflow considerations.
- [FlexSoC Model guide](../../../../../docs/reference/03_model_and_model_tests.md) and [plotting guidelines](../../../../../docs/reference/03_model_and_model_tests.md#engineering-numerical-plots): actual runner and artifact contracts.
