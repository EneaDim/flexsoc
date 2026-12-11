# 🛠️ End-to-end engineering workflows

Start with the two [main tutorials](../tutorials/readme.md).
These detailed worked projects integrate the design decisions, authored inputs,
real producers, verification and explicit handover. The guides are designed
for an ASIC engineer, not a demonstration of shell automation. Use the actual
fixture sources as reviewed example material, and reason about every contract
before accepting it. Commands are for a Bash terminal at the repository root;
stop on unexpected failure. No guide changes the shared IP library.

<a name="ip-development"></a>

## 🔧 IP development

The [manual lifecycle](ip/lifecycle.md) is the common executable procedure from
CDS to L1 Save/Load, L2 production, review, qualification, Save/Load and native
restored checks. Each profile adds its own engineering decisions and expected
behavior, rather than duplicating the procedure.

| Project | Principal engineering lesson |
| --- | --- |
| [ASIC IP workflow](ip/asic.md) | Synthesis through post-implementation analysis |
| [FSM controller](ip/fsm.md) | Generated registered FSM, independent model and native DV; CSR-free L2 limitation |
| 🔌 [GPIO](ip/gpio.md) | Register-controlled outputs, asynchronous input sampling, interrupts |
| ⏱️ [RV Timer](ip/rv_timer.md) | Cycle arithmetic, prescale, wrap and interrupt timing |
| 🔌 [UART](ip/uart.md) | Serial protocol, FIFO boundaries and host ownership |
| 🌐 [Ethernet](ip/ethernet.md) | Packet-level oracle, multiple clock/reset domains and PHY boundary |
| 🧮 [Single-clock DSP](ip/single_clock_dsp.md) | Fixed-point adaptive filtering and folded RTL |
| 🧮 [Multi-clock DSP](ip/multi_clock_dsp.md) | Detailed receiver timing recovery, CDC, configuration and numerical verification |

<a name="soc-development"></a>

## 🧩 SoC development

| Project | Principal engineering lesson |
| --- | --- |
| 🧩 [Processorless system](soc/processorless.md) | Composition, address map, UART bus master and three CSR fabrics |
| 🗃️ [AXI4 Full memory](soc/axi_memory.md) | Multi-host arbitration, IDs, bursts, memory and peripheral bridge |
| 🧩 [Ibex](soc/ibex.md) | RV32 firmware, native CPU endpoints, ROM/RAM, interrupts and serial observation |

The SoC guides exercise system composition and verification. They do not claim
an IP-style system qualification policy or full CPU/bus-standard compliance.
A released IP's attestation is scoped; a new parameterization or connection
must be verified in the system context.

The expected results are acceptance criteria, not precomputed measurements.
Use the actual native outcomes on your machine. See the [regression guide](../../tests/readme.md)
for automated checks and [stage references](../readme.md) for precise contracts.
