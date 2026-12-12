---
name: model-verification
description: Implement and run independent reference-model tests using FlexSoC native runners, preserve their evidence and identify uncovered or failed behavior.
---

Read the [profile](../../profile.md), [knowledge](../../kb/knowledge.md),
[Model guide](../../../../../../docs/reference/03_model_and_model_tests.md) and available Testplan.

1. Inspect `fx model --show` and `fx mtest --show`. Identify the actual model,
   intended requirements and unresolved assumptions. Missing Spec is a gap;
   actual model and test inputs are required for execution.
2. Author the appropriate native test entry point (use `fx mtest --setup`
   only when needed) with independent oracles, stable IDs and justified
   acceptance criteria. Use any local helper organization. Add a C Makefile
   only when the default compilation is insufficient.
3. On explicit acceptance request, run `fx mtest --validate`; this changes
   only acceptance Evidence, not the last execution.
4. Execute `fx mtest --run` when requested. Use GNU Octave (`--tool octave`, the default)
   for .m tests and `--timeout` if necessary. MATLAB is an optional backend
   only when explicitly requested. Use available real native tools;
   never simulate missing results or switch tools silently.
5. Inspect `fx mtest --show --json`, native logs, case outcomes and both
   Evidence records. If requested, generate `fx mtest --report` without
   re-execution. Report actual failures and gaps; do not alter the model or
   weaken acceptance criteria to obtain a green regression.
6. Hand off observed case IDs, quantitative results and limitations to the
   Traceability/Qualification or RTL DV role. No implicit downstream actions.

Use the [shared CLI skill](../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
