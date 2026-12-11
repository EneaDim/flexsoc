# 🔧 Design RTL

Design RTL is built incrementally. This section documents the target architecture and marks what is already implemented.

1. **CSR (RTL-1):** HJSON is authored. RegGen produces register RTL, C definitions/MMIO, Markdown and SystemRDL. See [CSR](csr/readme.md).
2. **Core (RTL-2, implemented):** authored SystemVerilog scaffold, editing and explicit acceptance, following the Model lifecycle. The core file and module can be selected independently of the public IP name. See [Core](core/readme.md).
3. **Interface-specific top (RTL-3, native Slang generation):** a shared functional core and register map, with distinct RegIface, TL-UL and AXI-Lite top directories. The top uses the same module name because only one variant is compiled at a time. See [Interfaces](interfaces/readme.md).
4. **Filelist and graph (RTL-4):** Slang-resolved source closure and AST boundary index per interface, each with independent Evidence. See [Filelist](flist/readme.md) and [Graph](graph/readme.md). The real Slang pipeline requires local tool validation.
5. **Clock, reset and SDC (RTL-5):** optional authored Config clock/reset domains and per-variant SDC acceptance plus restricted structural validation. See [SDC](sdc/readme.md).

The optional [FSM Generator](fsm/readme.md) accepts authored TXT/CSV and produces registered-state RTL, DOT and DV patterns. Publication into the core and native DV scenarios is explicit and independent of RTL/RTest acceptance.

Lint, CDC and RDC are independent DV RTL stages; see [Lint](../../dv/rtl/lint/readme.md), [CDC](../../dv/rtl/cdc/readme.md) and [RDC](../../dv/rtl/rdc/readme.md). They use the same Filelist/Graph infrastructure for IP and SoC. Functional and formal testbenches remain separate stages. L1 Model qualification is unchanged; successful CSR generation does not qualify L2. Package releases use verified compact payloads under `hw/ips/<name>/<version>/.flexsoc/`; Load restores ordinary workspace files.


Select the workspace and interface once with `FLEXSOC_WS` and `fx config --itf
<interface>`. Run Filelist before Graph or Lint, and Graph before SDC, CDC or
RDC. Each stage has its own Result and Evidence. SDC generates constraints;
it does not execute STA. CDC/RDC are structural screening, not signoff.
