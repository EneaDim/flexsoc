---
name: testplan
description: Allocate reviewed FlexSoC hardware requirements to independent functional-model and RTL verification objectives, including observable acceptance criteria and explicit coverage gaps.
---

Read the [profile](../../profile.md), [knowledge](../../kb/knowledge.md),
[Spec](../../../../../docs/reference/02_specification.md) and [Trace](../../../../../docs/reference/12_trace_qualification_release_and_reporting.md#trace) guides.

1. Inspect the active workspace with `fx spec --show`. Read reviewed TDS and
   requirements, identify missing information and confirm verification scope.
2. Map each requirement to an independently checkable objective. Select
   applicable numerical, functional, protocol, formal or structural methods;
   define conditions, expected values, tolerances and completion criteria.
3. Plan stable testpoint and case names. Use `model_cases`, `tests`, levels and
   existing L2 gate allocations according to the actual Trace contract.
   Record intended cases even when not yet implemented; never claim execution.
4. Write `spec/testplan.yaml`, preserving unrelated allocations and authoring
   decisions. Review coverage of requirements, gaps, ambiguous or redundant
   objectives and whether the oracle is independent of the DUT.
5. Present the plan for review. On explicit request to accept the revision,
   run `fx spec --validate` and inspect `fx spec --show`. Use Trace at the
   selected level when requested to observe links and available outcomes.
6. Hand the plan to Model and DV implementers. Do not run or generate producers
   implicitly, rewrite requirements to fit an implementation, or grant a
   qualification. Missing results are gaps until verified by real executions.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
