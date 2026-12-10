---
name: soc-integration
description: Import verified components, accept the authored SoC and generate the native integration RTL.
---

# SoC integration

1. Inspect the selected workspace, `fx config --show --options`, authored
   composition and address map. Set `fx config --itf <interface>` once for the
   physical fabric; do not repeat it for compatible downstream commands.
2. Run `fx soc --import --library hw/ips` (or the explicitly selected library)
   when the component selection requires an import. Inspect historical scope,
   inventory, integrity and applicability with `fx soc --show`.
3. Run `fx soc --validate` only after reviewing the authored bindings and
   verified import. Resolve failures explicitly; do not bypass acceptance.
4. Run `fx soc --run` to generate the native RTL. Use `--force` only for an
   intentional replacement of intact generator-owned files.
5. In independent downstream stages, run `fx flist --run` and
   `fx graph --run`, then the applicable `fx lint --run`, `fx sdc --run`,
   `fx cdc --run` and `fx rdc --run` operations. Check native tool availability
   and supported interfaces before running. CDC/RDC do not yet accept AXI Full.
6. Report actual results and Evidence, including unsupported or incomplete
   analyses. Keep functional simulation and qualification separate.

Use `--isolated` with explicit selectors for reproducible automation. Do not
alter release manifests, authored designs or native dependencies to make a
failed integration appear successful.

Use the [shared CLI skill](../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
