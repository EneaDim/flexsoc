# 🧩 SoC integration — architectural composition and system verification

## System design is a different engineering problem

An IP contract is necessary but not sufficient for a system. Define the
system use cases, external interfaces, initiators/targets, memory map, clocks,
resets, interrupts, firmware ownership, error responses and operating modes.
Composition selects release identities and local port/parameter bindings;
topology declares routing and fabric configuration. A device window must be
aligned and non-overlapping for the selected address model; master visibility
and connectivity are explicit. A protocol bridge changes timing and may
constrain bursts, outstanding operations, IDs or data width. State such
constraints before writing test sequences.

Functional system models can reuse independent component models and model
memory semantics; they are not proof that the generated arbiter, routing and
handshake implementation works. SoC verification must drive actual external
interfaces and observe actual effects, including transactions that traverse
more than one IP. A qualified IP snapshot is imported with provenance;
changes to instance parameters or surroundings may leave scope gaps. The
system must verify the instantiated configuration.

## Choose a lab

| Lab | Core learning objective |
| --- | --- |
| [Processorless SoC](../../e2e/soc/processorless.md) | UART is a real bus initiator; verify GPIO and Timer via the generated fabric |
| [AXI4 Full memory](../../e2e/soc/axi_memory.md) | Verify multiple external masters, memory, bursts and bridge restrictions |
| [Ibex firmware SoC](../../e2e/soc/ibex.md) | Compile real RV32 firmware and observe its execution, interrupt and memory effects |

Read the composition and xbar authored files before `soc --import` and
`--validate`. Identify every endpoint, address window and clock/reset domain;
calculate base+size-1 and reject overlaps. Inspect the actual import inventory
and `scope` of each instance. For a processor-based SoC, derive startup,
linker placement, ROM image, RAM and MMIO addresses from the chosen memory
map. Firmware compilation is an explicit engineering producer, not an
implicit part of SoC or RTL Tests.

After actual system generation and Graph, inspect the result using the
physical interface `ITF` selected by the lab:

```bash
fx soc --show --isolated
fx flist --show --itf "$ITF" --isolated
fx graph --show --itf "$ITF" --isolated
fx rtest --show --itf "$ITF" --isolated
fx evidence --summary --isolated
```

These views do not start a simulation. The E2E chapters show actual native
execution and results. A system-level transaction can pass while a corner
case, structural review or unverified parameter remains open. Record the
system's own accepted inputs and observations; do not apply the IP L2 policy
as if it qualified the entire SoC. For precise behavior see the
[SoC reference](../../design/soc/readme.md) and [Ibex integration](../../design/soc/ibex_integration.md).
