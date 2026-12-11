# Tutorials

Start with [installation](../quickstart/installation.md). Then choose one of two
complete projects. Run each in a fresh workspace, from the repository root.

| Tutorial | What you will build |
| --- | --- |
| [1. Develop and release an IP](ip.md) | GPIO: specification, model, CSR, RTL, DV, coverage, formal, qualification and package round-trip |
| [2. Build and verify a SoC](soc.md) | UART-controlled GPIO and Timer: composition, model, interconnect, RTL and system DV |

Use the [IP manual lifecycle](../e2e/ip/lifecycle.md) for individual authoring
steps, the [FSM lab](../e2e/ip/fsm.md) for a generated controller, or the
[other worked projects](../e2e/readme.md) for DSP, AXI memory and Ibex.

## Engineering reference

These chapters explain particular decisions in the two projects; they are not
additional mandatory tutorials.

| Topic | Reference |
| --- | --- |
| Requirements and test planning | [Specification](specification/readme.md) |
| Independent reference behavior | [Model](model/readme.md) |
| Register contract and hardware | [CSR and RTL](rtl/readme.md) |
| Clocks, resets and reviews | [Structural verification](verification/structural.md) |
| Drivers, monitors and scoreboard | [Functional verification](verification/functional.md) |
| Measured exercise | [Coverage](verification/coverage.md) |
| Assumptions and proof | [Formal](verification/formal.md) |
| Scoped handover | [Qualification](qualification/readme.md) |
| Composition and firmware | [SoC](soc/readme.md) |

Use the [stage reference](../readme.md) for exact command semantics. Missing
tools, skipped scenarios and open engineering reviews are not acceptance.
