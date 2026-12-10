# 🧩 Ibex integration

## Ownership and profile

The SoC owns composition, topology, adapter binding and generated RTL. Ibex is
an ordinary component with two native `req_rsp` master endpoints. Instruction
is read-only and carries the instruction-fetch attribute. Data supports byte
enables and writes. Each adapter accepts one outstanding request; the core may
present another request while waiting for a grant. No CPU-specific logic is
inside a fabric generator. TLGen and the PULP/OpenTitan RTL are unmodified.

The system uses single-clock TL-UL, RegIface or AXI4-Lite with a ROM, RAM,
UART host, GPIO and RV Timer. The CPU pin is `743aa1ac58a274d569e91814fc1b53e54ff804dd`.
`vendor/lowrisc_ibex.sources.json` identifies the selected original upstream
files, licenses, include directories and SHA-256 fingerprints. Vendor
acquisition is explicit. SoC import verifies these files before materializing
the closure. CPU qualification is a scope gap, not an IP L2 claim.

The candidate's OpenTitan cache RAM types differ from FlexSoC's existing pin.
The authored `hw/soc/rtl/ibex.sv` wrapper instantiates upstream `ibex_core` and
`ibex_register_file_ff` directly: RV32IMC, fast multiplier, no cache, CHERIoT,
secure mode or ECC. This avoids changing shared primitives or renaming packages.
The reusable library lives under `hw/ips/prim/`. `storage/fx_prim_ram.sv` and
`storage/fx_prim_rom.sv`
own synchronous storage. RAM supports byte write enables and retains contents
on reset; both primitives hold the read output while disabled. ROM uses an
elaboration-time packed image with explicit initialized-word count or
explicit initialization file. `soc/memory/soc_memory.sv`
composes either primitive with response timing, without a second storage array.
ROM is immutable; its protocol adapters reject writes.
`soc_tlul_memory.sv` uses native `tlul_adapter_sram`; `soc_reg_memory.sv`
serves RegIface directly and AXI4-Lite through native PULP `axi_lite_to_reg`.
The AXI4 Full profile uses the same storage with its existing detailed memory bridge.

## Firmware and verification

Static `sw/startup.S` and rendered `linker.ld.j2` and `soc.h.j2` form a BSP
from the same topology. The fixture explicitly compiles real C using an RV32 compiler
and the selected GPIO, timer and UART packages' register headers. The reset entry is ROM+0x80,
following 32 uncompressed four-byte trap-vector jumps at a 256-byte-aligned
base. Startup initializes stack, data and BSS before calling `main`. ELF load
segments generate the ROM word image; no simulator working-directory path is
needed. SoC validation records the image as an input; changing it invalidates
composition Evidence. Compilation is not a hidden SoC or RTest action.

The C fixture tests initialization, stack, arithmetic, RAM patterns, access
sizes, byte lanes, GPIO MMIO, timer configuration and IRQ delivery, machine
trap return, ECALL, unmapped load and rejected ROM store. Cocotb independently
observes timer IRQ and GPIO and reads the CPU signature in RAM via the UART
master. It checks RAM boundaries, byte lanes and reset/restart. Native E2Es
run the actual `fx` lifecycle including lint, for all three fabrics in both
direct and buffered configurations.
See [the tutorial](../../e2e/soc/ibex.md).

## Current limitations

The user reported a complete native TL-UL direct PASS at the reset UART rate:
1128 checks, zero failures, RTest Evidence CLEAN and integrity VERIFIED,
825.36 s end-to-end. Native acceptance of the other five profiles and the
accelerated serial fixture remains open. AXI4 Full stays external BFM-only until CVA6. The UART is a
serial master peer, not a CPU-controlled console in this fixture. Functional
reusable device drivers, UART TX/RX applications, optional RVFI tracing, Graph
profiling and system qualification are subsequent work.
No formal or system qualification is inferred from import or compilation.

## Template ownership

The common `templates/design/soc/soc.sv.j2` owns module ports and component
instances. Each fabric provides `interconnect/<protocol>/fabric.sv.j2` for
its wiring. TLGen supplies the native crossbar and package; the other fabrics
render their own PULP-based integration. Host adapters and common storage
are static RTL in `hw/ips/prim/soc/adapters/` and `hw/ips/prim/soc/memory/`. The invariant
Ibex wrapper is imported with its source fingerprint from `hw/soc/rtl/ibex.sv`.
The static RTL shares the verified source closure, not the generated crossbar
directory. BSP resources live in `templates/design/soc/sw/`; the explicit
build writes into `sw/build/`. Use a fresh workspace for this layout.

## Primitive modernization and native acceptance

RAM/ROM use `DataWidth`, `Depth`, `InitFile` and derived `AddrWidth`.
RAM takes byte enables; ROM takes read enable, `ImageWords` and packed `Image`.
Word zero is the least-significant word; unused ROM words read zero. The
packed representation replaces indexed unpacked assignment patterns that
failed in Verilator 5.050. No runtime ROM path or compatibility alias is used.
All elementary FlexSoC primitives are namespaced `fx_prim_` and organized by
function under `hw/ips/prim/`; see [library contracts](../../../hw/ips/prim/README.md).
The four sealed peripheral releases do not depend on the local primitive
subtree. The user reported native 32/64-bit storage PASS (2 cases), the
primitive suite PASS (12 cases) and Verible syntax PASS. Physical CDC and
qualification remain separate obligations.

The user verified all 29 pinned Ibex file fingerprints. The ROM packed-image
change resolved the blocking elaboration issue in the direct profile; all
four lint tools completed on that E2E. Review residual P0 findings (Slang 1,
Verilator 7) separately: successful analysis is not clean signoff. SDC was
PARTIAL and Graph reported 42 unresolved events.

## Serial regression timing

The Ibex fixture now connects the original UART CSR device endpoint, in
addition to its native host endpoint. The CPU programs its existing NCO
register before signaling boot completion. Both CPU firmware and the
pin-level scenario consume the same authored timing configuration. Default
NCO=8192 selects 781250 baud at 100 MHz; NCO=1208 selects the nominal 115200
baud reference. This does not change peripheral sources, Vendor pins,
physical UART framing, native simulator or the original qualification scope.
The complete `ibex_boot` scenario retains all previous checks; `ibex_smoke`
is an optional fast diagnostic, not an acceptance replacement. The current
fabric connectivity is unchanged in policy: all masters can reach the UART
CSR, but only the CPU configures it in the authored scenario. See the tutorial
for explicit build and run steps.
