<p align="center">
  <img src="assets/open-IP-SoC-logo.png" alt="FlexSoC logo" width="220">
</p>

<h1 align="center">FlexSoC</h1>

<p align="center">
  <strong>From specification to silicon. From reusable IP to complete SoCs.</strong>
</p>

<p align="center">
  The open engineering framework for digital hardware design, verification, implementation and qualification.
</p>

<p align="center">
  <a href="https://github.com/EneaDim/flexsoc/actions/workflows/ci.yml"><img src="https://github.com/EneaDim/flexsoc/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+"></a>
  <a href="docs/01_installation.md"><img src="https://img.shields.io/badge/Docker-Full%20Toolchain-2496ED?logo=docker&logoColor=white" alt="Docker full toolchain"></a>
  <a href="LICENCE"><img src="https://img.shields.io/badge/License-Apache%202.0-blue" alt="Apache 2.0"></a>
</p>

<p align="center">
  <a href="#get-started">🚀 Get started</a> ·
  <a href="#engineering-workflow">⚙️ Capabilities</a> ·
  <a href="#qualification-levels">🛡️ Qualification</a> ·
  <a href="docs/tutorials/readme.md">🎓 Tutorials</a> ·
  <a href="docs/readme.md">📚 Documentation</a>
</p>

---

Building digital hardware should be about **engineering the design, not rebuilding the engineering infrastructure** for every project.

FlexSoC (`fx`) brings functional modeling, RTL design, verification, ASIC implementation and SoC integration into a single, modular Python framework. It connects your engineering intent to real EDA executions, traceable results and reusable IP releases — without hiding the tools or taking control away from the engineer.

Whether you are developing a standalone IP, a DSP-intensive datapath or a complete processor-based system, FlexSoC gives you a consistent foundation to design, verify, analyze and evolve your hardware.

**One framework. Real engineering tools. Independent stages. Reusable results.**

<a name="why-flexsoc"></a>

## 💡 Why FlexSoC?

| | What makes FlexSoC different |
| --- | --- |
| 🎯 **Design from intent** | Connect specifications, requirements and test plans to reference models, RTL and observed verification results. |
| 🧩 **Work at your own level** | Start with an algorithm, standalone RTL or an ASIC implementation. Invoke only the stages you need, with their actual prerequisites. |
| 🔬 **Use real EDA tools** | Run native elaboration, simulation, formal verification, synthesis, timing, power and physical implementation through consistent interfaces. |
| 🛡️ **Trust the evidence** | Track inputs, outputs, provenance and requirement coverage. Distinguish current results from stale, missing or invalid evidence. |
| 📦 **Build once, reuse across systems** | Qualify, package and restore IP releases, then integrate them into larger designs without losing their engineering context. |
| 🤖 **Engineer with AI** | Combine explicit engineering contracts, typed APIs, structured knowledge bases and reusable agent skills with human-controlled development. |

<a name="get-started"></a>

## 🚀 Get started

### 🐳 Docker — the complete engineering environment

The full toolchain image provides the native engineering tools. The Git repository provides FlexSoC itself, its hardware libraries, templates and documentation. Update the framework without rebuilding the native toolchain.

**1. Download the toolchain and clone FlexSoC** (Linux or WSL):

```bash
docker pull ghcr.io/eneadim/flexsoc/flexsoc-1.0.0:full
git clone --branch main https://github.com/EneaDim/flexsoc.git
cd flexsoc
```

Already have a checkout? Skip the clone and run the next command from its root.

**2. Start the engineering environment** with a persistent, container-specific Python environment and host-owned files:

```bash
STATE="$HOME/.cache/flexsoc-docker/main"
mkdir -p "$STATE"

docker run --rm -it \
    --user "$(id -u):$(id -g)" \
    -e HOME=/state \
    -e UV_PROJECT_ENVIRONMENT=/state/venv \
    -e VIRTUAL_ENV=/state/venv \
    -v "$STATE:/state" \
    -v "$PWD:/workspace" \
    -w /workspace \
    ghcr.io/eneadim/flexsoc/flexsoc-1.0.0:full \
    bash
```

**3. Inside Docker**, synchronize the locked Python environment:

```bash
uv sync --locked --python /opt/flexsoc-venv/bin/python
source /state/venv/bin/activate

fx -h
fx doctor --show
```

Your workspaces, configuration, reports and releases remain on the host. Use a separate state directory for each independent checkout. The `full` tag is a convenient entry point; use the immutable reference in [`deploy/image.lock`](deploy/image.lock) for reproducible execution. See the [installation guide](docs/01_installation.md) for environment details, ownership and troubleshooting.

<details>
<summary><strong>🐍 Prefer a native Python environment?</strong></summary>

With Git, Python and uv installed, run from a FlexSoC checkout:

```bash
uv sync --locked
source .venv/bin/activate
fx -h
```

Python-based functional development does not require the full native EDA stack. Install additional tools only for the engineering operations that consume them. See [Installation](docs/01_installation.md).

</details>

### ✨ Your first workspace

From the repository root, in either environment:

```bash
fx config --init --name demo --version 1.0.0 --ws workspace/demo
cd workspace/demo
fx config --validate
fx config --show
fx spec --setup
```

FlexSoC automatically discovers the current workspace. Configuration and evidence live under `.fx/`; design sources and results remain accessible as ordinary project files.

**Next:** follow the [Quickstart](docs/04_quickstart.md) for your first executable workflow or dive straight into the [engineering tutorials](docs/tutorials/readme.md).

<a name="engineering-workflow"></a>

## ⚙️ One framework, the digital engineering lifecycle

```mermaid
flowchart TD
    S[Specification and engineering intent] --> M[Functional modeling and verification]
    S --> R[CSR and RTL design]
    M -. Reference vectors .-> V[Structural, functional and formal DV]
    R --> V
    R --> SYN[Logic synthesis and PPA exploration]
    SYN --> IMP[Physical implementation]
    SYN --> POST[Gate-level verification, timing and power]
    IMP --> POST
    M --> E[Evidence, traceability and qualification]
    V --> E
    POST --> E
    E --> P[Qualified IP releases]
    P --> SOC[SoC composition and system verification]
```

Arrows describe engineering relationships and artifact consumption, not an automatic execution sequence. Each stage owns its inputs, operations and results. FlexSoC does not silently launch unrelated producers or accept their outputs on your behalf.

| Engineering domain | Capabilities |
| --- | --- |
| 📝 **Specification** | Concept and technical specifications, requirements, test plans and verification allocation. |
| 🧮 **Functional modeling** | Python, C and GNU Octave reference models, numerical tests, portable test vectors and interactive HTML reports. |
| 🏗️ **RTL design** | Register banks and generated software collateral, SystemVerilog, interface tops, ordered filelists, elaborated graphs, FSM inspection and SDC constraints. |
| 🔍 **Verification** | Lint, clock/reset domain crossing analysis, testbench generation, native simulation, reusable scenarios, waveforms, coverage and formal CSR verification. |
| 📈 **Logical implementation** | Technology mapping, synthesis, power-performance-area exploration, static timing, gate-level simulation, equivalence and activity-based power analysis. |
| 🏭 **Physical implementation** | Floorplanning, placement, clock-tree synthesis, routing, extracted timing and post-route analysis through OpenROAD and ORFS. |
| 🔗 **Engineering records** | Evidence integrity, requirement traceability, scoped qualification, review reports and portable IP releases. |

Explore the [engineering reference](docs/reference/readme.md) for command contracts, inputs, outputs and the underlying technical methods.

## 🧠 Build the hardware that matters

FlexSoC is designed to support a wide range of digital systems, from a single reusable component to a complex hardware/software platform.

| Design space | Engineering focus |
| --- | --- |
| 🔧 **Complete digital IP** | Control logic, protocols, register maps, interfaces, datapaths, interrupts and reusable verified hardware components. |
| 📡 **DSP-intensive designs** | Algorithm-to-RTL development, fixed-point arithmetic, numerical accuracy, adaptive processing, high-throughput pipelines and performance/area trade-offs. |
| ⏱️ **Multi-clock architectures** | Clock and reset intent, asynchronous communication, CDC/RDC analysis and verification across independent domains. |
| 🧱 **Processorless SoCs** | IP composition, address maps, memories, peripheral integration, interconnect and system-level verification. |
| 💻 **Processor-based SoCs** | RISC-V integration, memory-mapped peripherals, BSP and bare-metal firmware with Ibex; an architecture targeting richer CVA6-based AXI4 systems and Linux workloads. |

Compose systems using reusable IP and shared hardware libraries. Work with TL-UL, RegIface, AXI4-Lite and AXI4 fabric where supported by the selected system profile. Refer to the [SoC integration reference](docs/reference/13_soc_integration.md) for the validated configurations and integration boundaries.

<a name="qualification-levels"></a>

## 🛡️ Engineering qualification — confidence at every abstraction

FlexSoC organizes engineering assurance around five levels, from functional intent to the final physical design. Qualification evaluates explicit criteria against actual evidence, rather than counting completed commands.

| Level | Engineering objective |
| --- | --- |
| **L1 · Functional** | Verify the reference model against specifications, requirements and allocated functional tests. |
| **L2 · RTL** | Establish RTL correctness through structural checks, functional simulation, coverage and applicable formal proofs. |
| **L3 · Logical implementation** | Assess the mapped design through synthesis, timing, power and gate-level verification. |
| **L4 · Physical implementation** | Assess the placed and routed design with post-implementation timing and power analysis. |
| **L5 · Physical signoff** | Establish technology-specific physical acceptance using applicable layout verification and release criteria, such as DRC and LVS. |

Levels define engineering objectives, not automatic promotions or independent foundry certifications. Consult the [qualification reference](docs/reference/12_trace_qualification_release_and_reporting.md#qualification-levels) for executable policies, exact gates, scopes and acceptance boundaries.

## 📦 Reusable IP. Portable engineering workspaces.

FlexSoC separates working designs from qualified release artifacts. Develop an IP, establish the applicable qualification, publish an attested snapshot and restore it for reuse or further development.

```mermaid
flowchart LR
    A[Engineering workspace] --> B[Scoped qualification]
    B --> C[IP release library]
    C --> D[Restored workspace]
    C --> E[SoC integration]
```

For example, from a workspace with a current L1 qualification for TL-UL:

```bash
fx package --save --level L1 --itf tlul --library ../releases
```

Restore a release with `fx package --load`. The framework verifies and restores the sealed payload; no manual extraction is required. See the [Package reference](docs/reference/12_trace_qualification_release_and_reporting.md#package) for the complete release contract.

Docker does not require a separate import/export system. The mounted repository keeps your workspaces and releases on the host. To transfer an unfinished design, preserve the complete workspace, including `.fx/`. To transfer just the authored configuration, use `.fx/settings.json` and validate it in the target workspace; settings alone do not transfer accepted evidence. Review environment-specific paths and verify evidence when moving between environments.

## 🔬 Powered by real engineering tools

FlexSoC builds on the open-source EDA ecosystem rather than replacing it with simulated tool results.

| Domain | Tools and technologies |
| --- | --- |
| Functional modeling | Python, pytest, GCC, GNU Octave |
| RTL and structural analysis | OpenTitan RegGen, Slang, Verible, sv2v |
| Simulation and verification | Verilator, Cocotb, Icarus Verilog, GTKWave, Surfer |
| Formal verification | Yosys, SymbiYosys, EQY, Bitwuzla, Boolector |
| ASIC synthesis and analysis | Yosys/ABC, OpenSTA, technology libraries |
| Physical implementation | OpenROAD, ORFS, KLayout |
| Firmware | RISC-V GCC and Binutils |

The full Docker toolchain brings these environments together. Native tools, Python dependencies and the verified runtime image are independently pinned. Technology data and vendor sources have their own provenance and licensing requirements.

## 🤖 Built for engineers, automation and AI-assisted development

Use FlexSoC interactively or integrate individual engineering operations into your own workflows:

- **CLI:** consistent `fx` commands for setup, validation, execution, inspection and reporting, where supported by the stage.
- **Python API:** typed requests and results for independent stage execution, automation and integration.
- **Engineering artifacts:** inspectable files, native logs, structured JSON, HTML reports and sealed evidence.
- **Agent knowledge:** specialized engineering profiles, domain knowledge bases, reusable skills and explicit engineering contracts for AI-assisted design and verification.

Engineers and agents work with the same public operations and evidence. A successful tool invocation is not automatically a successful verification or qualification result; decisions remain tied to actual engineering observations.

Explore the [public API](src/flexsoc/api/README.md), [engineering architecture](docs/02_architecture.md) and [agent knowledge and skills](agents/readme.md).

<a name="documentation"></a>

## 📚 Documentation — go deeper

The README is your entry point. The documentation is where the engineering detail lives.

| Start here | What you will find |
| --- | --- |
| 📖 [Documentation index](docs/readme.md) | The complete learning and reference path. |
| 🚀 [Installation](docs/01_installation.md) · [Quickstart](docs/04_quickstart.md) | Environment setup and first executable results. |
| 🧭 [Architecture](docs/02_architecture.md) · [Workspace and Config](docs/03_workspace.md) | Framework boundaries, project context and lifecycle. |
| ⚙️ [Engineering reference](docs/reference/readme.md) | Detailed command contracts, methods and artifacts. |
| 🎓 [Project tutorials](docs/tutorials/readme.md) | Hands-on IP, DSP and SoC workflows, with authored fixtures and step-by-step commands. |
| 🛠️ [Development guide](docs/development/readme.md) | Execution internals, testing, coding style and reporting. |
| 🐳 [Deployment](deploy/readme.md) | Toolchain build, immutable images and continuous integration. |
| 🤖 [Agents](agents/readme.md) | Domain knowledge, engineering skills and agent profiles. |

<a name="repository-and-development"></a>

## 🛠️ Contributing

FlexSoC is a modular framework with explicit engineering boundaries. Contributions to tool integration, numerical modeling, verification, implementation, portability and documentation are welcome.

Start with [AGENTS.md](AGENTS.md) for the engineering contract and [the test guide](tests/readme.md) for regression procedures. The repository includes unit, integration and end-to-end tests, executed in CI against the pinned native toolchain. The CI badge above reflects the reported workflow status.

## 📄 License

FlexSoC is distributed under the [Apache License 2.0](LICENCE). Imported sources, external tools and technology data retain their respective licenses and notices.

<a name="supported-scope-and-next-steps"></a>

## 🌱 Build with FlexSoC

Start with a functional idea. Turn it into hardware. Verify it with real tools. Preserve the evidence. Reuse it in a larger system.

**Your design. Your engineering decisions. One framework to connect them.**

[🚀 Get started](#get-started) · [🎓 Explore the tutorials](docs/tutorials/readme.md) · [📚 Read the documentation](docs/readme.md)
