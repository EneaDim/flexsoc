---
name: csr-design
description: Author and validate HJSON register banks and generate native CSR collateral with FlexSoC.
---

# CSR design

1. Inspect Config, the available TDS and any existing HJSON. Identify bank
   ownership, clock/reset, offsets, field access and unresolved requirements.
2. Use `fx csr --setup` only if a scaffold is needed. Edit the HJSON; do not
   introduce dummy registers. Review field reset and access semantics.
3. Run `fx csr --validate` to accept the current authored inventory. Inspect
   diagnostics. This is not a complete semantic or hardware access test.
4. Generate the required collateral explicitly using `fx csr --rtl`, `--sw`,
   `--py`, `--doc` or `--export`. Use `--force` only to replace owned outputs.
   Report unavailable RegGen dependencies rather than substituting a generator.
5. Inspect `fx csr --show` and Evidence. Compare field definitions with the
   reviewed design. Hand off access/side-effect verification to DV.

Missing Spec is a gap, not a generation prerequisite. Do not edit generated
files or claim qualification from an accepted or recorded CSR snapshot.

Use the [shared CLI skill](../../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
