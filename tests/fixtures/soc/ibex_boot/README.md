# Ibex bare-metal system

## Purpose

Authored reference inputs for the ibex bare-metal system profile.

## Source layout

`settings.json`, `soc.hjson`, `xbar.hjson`, `profile.py`, firmware `test_boot.c`, `build.py`, and boot scenarios under `dv/rtl/functional/scenarios/`.

## Workflow

Follow the [Ibex tutorial](../../../../docs/tutorials/05_processor_soc.md); build firmware explicitly and run the actual boot E2E. No implicit software build is part of SoC generation.
See the [shared fixture contract](../README.md) and [SoC guide](../../../../docs/reference/13_soc_integration.md).
