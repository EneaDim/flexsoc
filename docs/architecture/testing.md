# 🧪 Test architecture

A public stage contract starts at `FlexSoCCLI` or the installed `fx` executable:
CLI → API → LocalExecutor → Task → Result → rendering. Test actual outputs,
exit codes, artifacts, freshness, integrity and the absence of unwanted effects.

Unit is a focused stage lifecycle with its minimum technical prerequisites.
Integration exercises interactions across stages. E2E exercises complete
engineering workflows and release lifecycles through the installed entry point.
Pure domain/component tests remain appropriate for algorithmic invariants and
policy truth tables; controlled inputs are never evidence of native success.
No fake native executable, fake tool output or simulated passing stage is allowed
in a public contract test. Use real Python, GCC, Octave, RegGen, Slang, Verilator,
Cocotb and Formal tools when required. Use GNU Octave for `.m` regression cases;
MATLAB is not a regression prerequisite. Missing prerequisites produce explicit
SKIP; `--require-eda` turns any skip into a failing acceptance run.

Keep test directories aligned with the stage owner. Use `tests/support/cli.py`
for common command capture and `tests/support/paths.py` for repository paths;
no helper silently runs unrelated producers. Author or copy fixture inputs into
isolated temporary workspaces. Deduplicate only when actual inputs, behavior and
assertions are equivalent; parameterize distinct transports, profiles or cases.
The [test guide](../../tests/readme.md) contains the regression commands and
coverage map.
