# Multiple native UART hosts on TL-UL

## Purpose

Authored reference inputs for the multiple native uart hosts on tl-ul profile.

## Source layout

`soc.hjson`, `xbar.hjson` and `dv/rtl/functional/scenarios/dual_host.py`. Reuse the UART TL-UL Config.

## Workflow

Select `tlul`; run `tests/e2e/test_soc_tlul_multi.py` for the multi-host scenarios.
See the [shared fixture contract](../README.md) and [SoC guide](../../../../docs/reference/13_soc_integration.md).
