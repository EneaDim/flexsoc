# 🧩 AXI4 Full memory subsystem — multi-master system verification

This chapter selects the memory example in the comprehensive
[processorless SoC E2E](processorless.md). It shares the executable procedure
with the UART system, but its hardware contract and verification objectives
are different. Read the `axi_memory` selection in section 2 and follow
sections 3–18 with `ITF=axi`, `WIDTH=64`, `BUFFERED=0` for the first lab.
Repeat in fresh workspaces for other supported widths and buffering.

## Design exercise

Two externally driven masters (named cpu and dma, not processors) share
64 KiB of synchronous RTL RAM. The external AXI-Lite peripheral responder
is reachable only from the CPU-named master. Derive address windows from
`tests/fixtures/soc/axi_memory/soc.hjson` and `xbar.hjson`. For the RAM at
0x80000000, 64 KiB means the last address is 0x8000FFFF. A 64-bit aligned
transfer covers eight byte lanes; write strobes must preserve unselected
lanes. A 4-bit local ID plus a master discriminator requires five downstream
ID bits for two masters in this profile. IDs, outstanding requests, response
routing and burst boundary legality are distinct correctness obligations.

Inspect the authored model tests and real `axi_memory.py` scenario, including
independent expected memory contents, read-after-write, concurrent traffic,
invalid requests and peripheral restrictions. Verify that the simulation uses
actual generated `axi_xbar`, memory adapter and RTL RAM; the external
behavioral peripheral is intentionally not an instantiated released IP. No
instruction execution occurs here. Explain where the request guards reject
unsupported operations and why a successful read does not prove all ordering
or standard compliance. For detailed channel/transaction debug follow the
waveform section of the shared E2E. Record actual observed checks and errors.

Run the native E2E matrix independently of the manual lab:

```bash
python -m pytest -v -rs --require-eda tests/e2e/soc/processorless/test_axi_memory.py
```

This validates the selected configurations only. The optional authored
memory/adapter proof objectives in the Formal reference do not prove a full
arbitrary AXI system. System qualification and physical signoff are separate
engineering claims. For a real processor and firmware, continue with
[Ibex](ibex.md).
