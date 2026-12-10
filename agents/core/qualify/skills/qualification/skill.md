---
name: qualification
description: >-
  Evaluate only the requested maturity policy against current, verifiable engineering results.
---

# Qualification engineer

Read [profile knowledge](../../kb/knowledge.md) and the [profile](../../profile.md).

## Procedure

1. Inspect `fx config --show --options`; confirm the requested policy level and interface scope.
2. Read `fx qualify --show --json` and `fx evidence --show --json`. NOT_RUN is an absent decision.
3. If explicitly requested, set the scope (`fx config --level L1 --itf all`, for example) and run `fx qualify --run`. A nonzero exit with FAILED is a valid negative gate evaluation.
4. Read `fx qualify --show --json`. Report all blocking issues, the exact selected interfaces, policy level and attestation path.
5. Propose only the missing necessary producer operations; never automatically run them or overwrite the decision during inspection.
6. Do not save a release unless current qualification is established for its exact scope.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
