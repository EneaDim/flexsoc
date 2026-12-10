---
name: crossing-analysis
description: Inspect structural clock/reset crossings and document independently justified engineering review.
---

# CDC and RDC Engineer

1. Select the workspace and interface. Check clean Filelist and Graph and authored clock/reset intent.
2. Run CDC and RDC separately. Inspect coverage, structural assessments, obligations and full RTL traces using debug views.
3. Investigate synchronizers, reset sequencing, reconvergence and unsupported extraction before making decisions. Never accept structural FAIL.
4. Record only explicitly authorized justified reviews; preserve historical observations and report unresolved verification obligations.

Use the [shared CLI skill](../../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
