<a name="flexsoc-documentation"></a>

# 📚 FlexSoC Documentation

**Learn digital hardware engineering. Design with intent. Verify with evidence. Reuse qualified IP.**

Welcome to the FlexSoC engineering documentation. Whether you are learning digital design, teaching a laboratory, exploring an ASIC architecture or developing reusable IP, start at the abstraction that answers your engineering question.

[🏠 Project README](../README.md) · [🚀 Quickstart](04_quickstart.md) · [📖 Reference](reference/readme.md) · [🎓 Tutorials](tutorials/readme.md)

---

<a name="get-started"></a>

## 🚀 Get started

| Guide | What you will learn |
| --- | --- |
| [01 · Installation and engineering environment](01_installation.md) | Set up Docker or a native environment, inspect tool versions and fetch vendor inputs. |
| [02 · Architecture](02_architecture.md) | Understand the engineering stages, software layers and their ownership. |
| [03 · Workspace and Config](03_workspace.md) | Initialize a project, resolve context and express clock/reset/interface intent. |
| [04 · Quickstart](04_quickstart.md) | Execute a first functional contract, save and restore an IP, and run a native RTL simulation. |

<a name="use-flexsoc"></a>

## 🧭 Use FlexSoC

| Destination | When to use it |
| --- | --- |
| [📖 Engineering reference](reference/readme.md) | Find the engineering background, inputs, CLI options, generated artifacts and limitations for a specific stage. |
| [🎓 Project tutorials](tutorials/readme.md) | Work through five guided design projects with authored fixtures and public commands. |
| [🛡️ Lifecycle and Evidence](reference/01_lifecycle_and_evidence.md) | Understand what a passing, stale, missing or invalid result actually means. |

## 🎓 Learning and teaching paths

| Starting point | Suggested reading |
| --- | --- |
| New to digital design | Quickstart → Specification → Reference Model → RTL Design |
| Verification course | Structural Verification → Functional Verification → Formal Verification |
| DSP and architecture research | Model Tests → RTL Design → Technology and Synthesis → Timing and Power |
| ASIC design laboratory | Technology and Synthesis → Physical Implementation → Gate Verification and Signoff |
| System integration | Qualification and Package → SoC Integration |

These are reading paths, not mandatory execution sequences. Select a tutorial that matches the learning objective, and use the owning reference when an engineering concept or command needs explanation.

## 🧠 Engineering maturity

| Level | Engineering question |
| --- | --- |
| **L1 · Functional** | Does the reference model meet its allocated requirements? |
| **L2 · RTL** | Does the hardware implementation meet the scoped RTL verification policy? |
| **L3 · Logical implementation** | What does the mapped implementation demonstrate about timing, power and gate behavior? |
| **L4 · Physical implementation** | What does the placed and routed implementation demonstrate? |
| **L5 · Physical signoff** | What technology-specific closure and acceptance criteria must be satisfied? |

The levels distinguish engineering questions, not automatic promotion. For the actual executable policy and scope, see [Qualification](reference/12_trace_qualification_release_and_reporting.md#qualification).

> [!IMPORTANT]
> A generated artifact, a successful process exit and a qualified result are different observations. Inspect the result, Evidence and scope before making an engineering claim.

<a name="develop-flexsoc"></a>

## 🛠️ Develop FlexSoC

| Resource | Purpose |
| --- | --- |
| [Development guide](development/readme.md) | Execution internals, testing, coding style and reporting. |
| [Repository tests](../tests/readme.md) | Regression infrastructure and executable contracts. |
| [Deployment](../deploy/readme.md) | Native toolchain and container infrastructure. |
| [Agent profiles and skills](../agents/readme.md) | Reusable domain knowledge and engineering procedures. |
| [Contributor contract](../AGENTS.md) | Permanent repository engineering rules. |

---

**Ready to begin?** Prepare your [engineering environment](01_installation.md), then create a workspace in the [Quickstart](04_quickstart.md).
