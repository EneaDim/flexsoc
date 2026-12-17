<a name="tutorials"></a>

# 🎓 Hands-on engineering tutorials

**Learn by designing, verifying, implementing and reusing real hardware projects.**

Each guided project connects engineering theory to actual commands and observed results. Begin with [installation](../01_installation.md), then use a fresh workspace for every exercise. Stop on unexpected failures rather than accepting an incomplete result.

## 🧪 Choose your laboratory

| Tutorial | What you will build |
| --- | --- |
| [01. Ethernet MAC](01_ethernet.md) | Packet oracle, MII/GMII, CSR, CDC/RDC, formal and scoped release |
| [02. Single-clock DSP](02_single_clock_dsp.md) | Fixed-point adaptive filtering and portable Model/RTL vectors |
| [03. Multi-clock DSP](03_multi_clock_dsp.md) | Receiver timing recovery and clock-domain verification |
| [04. Processorless SoC](04_processorless_soc.md) | UART-controlled GPIO and Timer, composition and system DV |
| [05. Processor-based SoC](05_processor_soc.md) | Ibex, RV32 firmware and observed system execution |
| [06. Bottom-up module](06_bottom_up_module.md) | CSR-free authored top, Model vectors, direct-pin RTL and mapped characterization |

Each tutorial includes its own executable lifecycle, explicit SDC-backed CDC/RDC, independent DFT screening, and inspection of the standalone TB workspace. Ethernet, Single and Multi include a concrete Model export and RTL import of the same checked vectors. The SoC tutorials retain their system-specific oracles and firmware workloads rather than inventing a numerical vector dependency. The Single Clock DSP includes the mapped and physical ASIC continuation; the processorless tutorial includes the AXI4 Full memory variant.

## 🎯 Suggested learning routine

1. Read the specification and identify the engineering question.
2. Follow the authored inputs and public commands for the current stage.
3. Inspect the observed output and Evidence; explain the result before continuing.
4. Record limitations and investigate failures using the owning reference.
5. Save a release only after the requested qualification is current.

For a course, use one abstraction at a time; for independent study, follow a complete project. A tutorial is an exercise, not a guarantee of success on every environment.

## 🏫 Using the laboratories in a university course

The six projects can be taught as independent practical modules. Choose a lab by its engineering question, not by an assumed mandatory pipeline.

| Course topic | Suggested laboratory and checkpoint |
| --- | --- |
| Digital systems and communication | [Ethernet MAC](01_ethernet.md): packet contract, CRC, RTL and crossing review. |
| Numerical DSP and fixed-point design | [Single-clock DSP](02_single_clock_dsp.md): arithmetic, independent oracle and RTL replay. |
| Multi-clock and streaming systems | [Multi-clock DSP](03_multi_clock_dsp.md): timing recovery, elastic transfer and CDC/RDC. |
| ASIC design and architecture exploration | [Single-clock DSP, ASIC continuation](02_single_clock_dsp.md#asic-continuation-from-one-verified-vector-to-l4): mapped and physical observations. |
| On-chip interconnect | [Processorless SoC](04_processorless_soc.md): address decoding, CSR fabrics and AXI4 Full channels. |
| Hardware/software co-design | [Processor-based SoC](05_processor_soc.md): linker/startup agreement, firmware and external observations. |

### 📝 Suggested assessment

For each selected checkpoint, ask students to submit a short engineering notebook containing:

- The question, assumptions, project identity, toolchain identity and selected scope.
- The authored or changed input and why it is necessary.
- The actual command, observed output and the relevant recorded artifact.
- Interpretation of one successful check and one limitation or unresolved observation.
- A justified next action; when relevant, a current qualification and restored release.

Evaluate the reasoning and the trace to observed evidence, not just the presence of a green status. For an extension, ask students to predict the effect of one controlled change before running it in a separate workspace. Preserve the baseline so both results remain comparable.

> [!TIP]
> For shared laboratories, pin the same framework revision and image digest across machines. Keep workspaces and private release libraries separate for each student or group. Use host-visible reports and waveforms when the container has no display.

<a name="engineering-reference"></a>

## 📖 Engineering reference

Read the [numbered engineering reference](../reference/readme.md) for concepts
and practical labs. Stage guides own exact options and artifact semantics.
Missing tools, skipped scenarios and open engineering reviews are not acceptance.

<a name="guided-engineering-sessions"></a>

## 🧭 Guided engineering sessions

Run one public operation at a time in the selected workspace. Record its
actual exit status, native results, Evidence and scope before proceeding.
Treat UX observations separately from technical failures. After a verified
correction, update the authoritative reference or tutorial, and the affected
agent knowledge or skill following the [shared CLI skill](../../agents/shared/skills/flexsoc-cli/skill.md#learning-from-guided-e2e-sessions).
Do not convert a single passing run into a universal guarantee.
