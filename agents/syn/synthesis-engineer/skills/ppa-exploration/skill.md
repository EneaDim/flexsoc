---
name: ppa-exploration
description: Compare measured SYN, post-synthesis STA and power results before physical implementation.
---

# Synthesis PPA exploration

Read [ABC reference](../../kb/abc.md). Use the existing stage APIs or CLI;
never call a technical producer through another Task.

1. Freeze accepted RTL, SDC, PDK, specialization, tool versions and activity
   assumptions. Use `area3` as the reference unless explicitly overridden.
2. For each profile use independent attempts or isolated workspaces. Edit and
   validate SYN settings explicitly, run SYN, and measure post-synthesis STA
   and Power Estimate. Preserve actual scripts, logs, result JSON and hashes.
3. Reject stale, corrupt, incomplete or incompatible results. Keep timing
   failures distinct from execution failures. Compare all configured corners,
   cell area/coverage, setup slack/TNS/endpoints, electrical checks, advisory
   hold, internal/switching/leakage power and runtime. Keep units explicit.
4. For workload comparisons, run gate-level verification on each candidate
   and use its own passing trace, test identity, scope, window and annotation
   coverage. Compare power per scenario, not across unrelated workloads.
5. Rank only valid comparable candidates; show Pareto points and diagnostic
   failures separately. Do not promote a candidate or run IMPL silently.
6. Report known hierarchy only, with attribution method and coverage. Flat
   scope names are not reliable exact module attribution. Record unknowns.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection and execution.
