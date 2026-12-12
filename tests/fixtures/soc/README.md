# FlexSoC system reference fixtures

## Purpose

These are authored, profile-specific system inputs and verification scenarios.
They exercise the same SoC and downstream RTL commands used by normal
workspaces. They are not generated RTL or qualified package snapshots.

## Source layout

Each profile has `soc.hjson`, `xbar.hjson` and a README. A profile owns
`settings.json` when it needs an independent Config, otherwise it reuses
`uart_tlul/settings.json`. Profile-specific native model and RTL scenarios
are under `dv/model/scenarios/` and `dv/rtl/functional/scenarios/` when needed.
A standalone fabric bench (`fabric_tb.sv`) tests that protocol separately.
Keep shared helpers in one place; do not copy identical Config or scenarios
into every profile. No empty directories are required.

| Profile | Purpose |
| --- | --- |
| [uart_tlul](uart_tlul/README.md) | Processorless TL-UL UART host and CSR peripherals |
| [uart_reg_iface](uart_reg_iface/README.md) | RegIface equivalent and native fabric bench |
| [uart_axi_lite](uart_axi_lite/README.md) | AXI4-Lite equivalent and native fabric bench |
| [uart_tlul_multi](uart_tlul_multi/README.md) | Independent native UART host endpoints |
| [axi_memory](axi_memory/README.md) | AXI4 external masters, RAM and AXI-Lite target |
| [ibex_boot](ibex_boot/README.md) | Pinned CPU, firmware, ROM/RAM and peripherals |

`drivers/` and `memory/` contain shared standalone native verification inputs.
`model_tests.py` is the shared pytest entry point for authored system model
scenarios. Preserve independent expected behavior; do not tailor a reference
model to match incorrect generated RTL.

## Workflow

Follow the [SoC guide](../../../docs/reference/13_soc_integration.md) in a new workspace. Select
one interface through `fx config --itf <interface>` after initialization,
create generic scaffolds, and seed the selected authored fixture as the
explicit authoring step. Import, validate and generate separately. Run
native downstream analyses and verification in their owning stages; do not
modify these fixtures or sealed IP releases during a test. Keep explicit
selectors and `--isolated` for reproducible scripted regressions.
