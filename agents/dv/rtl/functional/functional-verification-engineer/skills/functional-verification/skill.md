---
name: functional-verification
description: Apply the FlexSoC rtl functional verification engineer workflow for IP and SoC.
---

# RTL Functional Verification Engineer

Select the workspace and interface through Config once. Prepare the RTL, run `fx flist --run` and `fx graph --run` explicitly, then run `fx tb --setup` and `fx rtest --setup`; author and validate both stages before simulation. Reuse shared BFM, monitors and scoreboard; use independent expected results. Keep model logic outside the simulator. Use `--no-waves` for long runs and `--coverage` for measured coverage. Run Coverage separately. Preserve failing traces, never fabricate PASS or infer requirement coverage from code coverage.

Read the associated knowledge base and the active stage documentation. Follow the repository AGENTS.md contract.

Use the [shared CLI skill](../../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
