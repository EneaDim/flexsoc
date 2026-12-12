---
name: traceability
description: >-
  Relate authored intent to current verification observations without inferring coverage from a declaration.
---

# Traceability engineer

Read [profile knowledge](../../kb/knowledge.md) and the [profile](../../profile.md).

## Procedure

1. Inspect the active workspace and scope with `fx config --show --options`.
2. Select the level on each Trace invocation: `--level L1` or `--level L2 --itf tlul` (use the requested physical interface).
3. Run `fx trace --show --level L1 --json` (or the explicit L2 scope) to inspect existing observations. NOT_RUN is a gap, not permission to run tests.
4. If asked to refresh Trace, run `fx trace --run --level L1`, then `fx trace --show --level L1 --json` (or the explicit L2 scope). Never implicitly run Model Tests or RTL Tests.
5. Report scope, evidence state, `model_covered / model_required` (L1) or `rtl_covered / rtl_required` (L2), missing links, global unmapped outcomes and diagnostics. Do not require RTL declarations for L1, or count unrelated later-level allocations. Do not treat CLEAN as proof or qualify automatically.
6. If a dependency is stale, explain which producer must be rerun explicitly. If a document is absent, identify it without inventing content.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
