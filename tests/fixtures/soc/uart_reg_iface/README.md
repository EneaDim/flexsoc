# RegIface processorless UART system

## Purpose

Authored reference inputs for the regiface processorless uart system profile.

## Source layout

`soc.hjson`, `xbar.hjson` and `fabric_tb.sv`. Reuse the UART TL-UL Config and pin-level scenario.

## Workflow

Select `reg_iface`; run the SoC lifecycle and the independent RegIface fabric bench.
See the [shared fixture contract](../README.md) and [SoC guide](../../../../docs/reference/13_soc_integration.md).
