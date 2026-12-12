# AXI4-Lite processorless UART system

## Purpose

Authored reference inputs for the axi4-lite processorless uart system profile.

## Source layout

`soc.hjson`, `xbar.hjson` and `fabric_tb.sv`. Reuse the UART TL-UL Config and pin-level scenario.

## Workflow

Select `axi_lite`; run the SoC lifecycle and independent AXI4-Lite fabric checks.
See the [shared fixture contract](../README.md) and [SoC guide](../../../../docs/reference/13_soc_integration.md).
