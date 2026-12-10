---
name: soc-architecture
description: Define a coherent FlexSoC composition, explicit address map and system integration contract.
---

# SoC architecture

1. Inspect Config, system requirements, available releases and actual supported
   fabric profiles. Identify hosts, devices, clocks/resets and integration gaps.
2. Select the workspace (`FLEXSOC_WS`) and physical interface once with
   `fx config --itf <interface>`. Inspect `fx config --show --options` when needed.
3. Run `fx soc --setup` only to create missing authored scaffolds. Author the
   components in `soc.hjson` and their address windows and connectivity in
   `xbar.hjson`. Use explicit bindings and actual release identities.
4. Review the memory map, aperture alignment, access permissions, error
   behavior, parameter scope and firmware boundary. Do not invent timing or
   clock-domain handling that the selected profile does not support.
5. Hand off the composition for explicit import and validation. If useful,
   author an independent functional model and checks using Model/MTest, without
   requiring generated RTL or adding a new simulation framework.

Do not replace an existing authored file to fix a validation error. Read the
stage guide and report unresolved requirements and scope gaps explicitly.

Use the [shared CLI skill](../../../../../shared/skills/flexsoc-cli/skill.md) for workspace selection, execution and reporting.
