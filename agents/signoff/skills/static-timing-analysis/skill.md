---
name: static-timing-analysis
description: Evaluate constrained timing across accepted corners.
---

# Timing analysis engineer

1. Review the selected source abstraction and clock/reset timing intent.
2. Run STA independently; preserve native path and constraint reports.
3. Distinguish gating setup and post-implementation hold from measured pre-CTS hold
   violations (`ADVISORY`): retain slack and endpoint counts without lowering the
   aggregate STA status. Missing paths and independent constraint/electrical
   diagnostics still require their own review.
4. Use exact mapped aliases and do not invent RTL source correlations.

Read the [signoff profile](../../profile.md) and [knowledge base](../../kb/knowledge.md).
Use the [shared CLI skill](../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
