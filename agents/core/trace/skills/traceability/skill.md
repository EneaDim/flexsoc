---
name: traceability
description: >-
  Relate authored intent to current verification observations without inferring coverage from a declaration.
---

# Traceability engineer

Read [profile knowledge](../../kb/knowledge.md) and the [profile](../../profile.md).

## Procedure

1. Inspect the active workspace and scope with `fx config --show --options`.
2. Select `fx config --level L1` or `fx config --level L2 --itf tlul` (use the requested physical interface).
3. Run `fx trace --show --json` to inspect existing observations. NOT_RUN is a gap, not permission to run tests.
4. If asked to refresh Trace, run `fx trace --run`, then `fx trace --show --json`. Never implicitly run Model Tests or RTL Tests.
5. Report evidence state, current coverage counts, missing links, unmapped outcomes and diagnostics. Do not treat CLEAN as proof or qualify automatically.
6. If a dependency is stale, explain which producer must be rerun explicitly. If a document is absent, identify it without inventing content.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
