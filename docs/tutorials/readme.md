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

Each tutorial includes its own executable lifecycle. The Single Clock DSP includes the mapped and physical ASIC continuation; the processorless tutorial includes the AXI4 Full memory variant.

## 🎯 Suggested learning routine

1. Read the specification and identify the engineering question.
2. Follow the authored inputs and public commands for the current stage.
3. Inspect the observed output and Evidence; explain the result before continuing.
4. Record limitations and investigate failures using the owning reference.
5. Save a release only after the requested qualification is current.

For a course, use one abstraction at a time; for independent study, follow a complete project. A tutorial is an exercise, not a guarantee of success on every environment.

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
