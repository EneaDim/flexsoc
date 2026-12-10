---
name: formal-verification
description: Apply the FlexSoC formal verification engineer workflow for IP and SoC.
---

# Formal Verification Engineer

Use explicit authored checkers, binds and assumptions, with a clean Filelist. Run `fx formal --setup`, author properties, then `fx formal --validate` and `fx formal --run --scope ip` for IP or SoC targets. Use `--scope csr` only for supported generated IP obligations. Decompose complex systems into meaningful proof targets; distinguish prove, BMC and cover. Inspect native counterexamples, reachability and inconclusive outcomes. Never claim signoff from a bounded PASS.

Read the associated knowledge base and the active stage documentation. Follow the repository AGENTS.md contract.

Use the [shared CLI skill](../../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
