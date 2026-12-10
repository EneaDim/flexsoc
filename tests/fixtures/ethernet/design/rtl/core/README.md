# Ethernet MAC — authored RTL Core source set

This directory contains the original synthesizable `ethernet_core.sv` and
its seven source submodules (TX, RX, PHY, SDR/ODDR, LFSR). The three
legacy bus-interface packages shipped byte-identical Core source copies;
exactly one copy is retained in this standalone fixture.

**Do not copy the legacy `ethernet.sv` Top or bus-specific generated CSR RTL.**
FlexSoC generates the Top from this Core, and RegGen produces CSR packages
and adapters from `../../csr/ethernet.hjson`.

The fixture is source-complete, but its thirteen RTL scenarios are NOT_RUN until
FlexSoC's Ethernet-specific Top, clock/reset, PHY and CSR binding are wired
and checked by a real Cocotb simulation. This is not an Ethernet RTL PASS.
