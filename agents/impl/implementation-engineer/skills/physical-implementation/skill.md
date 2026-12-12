---
name: physical-implementation
description: Implement the accepted netlist using explicit physical controls and verified ORFS checkpoints.
---

# Physical implementation engineer

1. Inspect accepted synthesis output, timing constraints and physical settings.
2. Use native ORFS checkpoint targets; preserve compatible attempt outputs and avoid editing the database in place.
3. Use measured area, timing and congestion for physical policy changes. Do not waive routing failures.
4. Keep extracted GDS and physical signoff claims distinct.

Use the [shared CLI skill](../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
