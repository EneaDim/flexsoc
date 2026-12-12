<p align="center">
  <img src="assets/open-IP-SoC-logo.png" alt="FlexSoC logo" width="220">
</p>

# FlexSoC

**Accelerate contract-driven digital IP and SoC engineering.**

FlexSoC (`fx`) structures the development, verification and qualification of
reusable digital hardware. It connects engineering intent to reference models,
RTL, real tool executions and scoped release attestations. A common lifecycle
makes results inspectable, reproducible and transferable across projects,
engineers and automated workflows without hiding the underlying engineering.

<a name="why-flexsoc"></a>

## 💡 Why FlexSoC?

- **Contract-driven development:** capture specifications, requirements and
  verification plans before linking them to observed functional and RTL results.
- **Stage autonomy:** execute the selected engineering operation with its actual
  prerequisites; no implicit upstream producers or automatic acceptance.
- **Evidence and traceability:** track exact input/output revisions, provenance,
  native results and requirement coverage. Distinguish stale evidence, corrupted
  artifacts, incomplete verification and technical failures.
- **Progressive qualification:** evaluate explicit gates for a selected design,
  level and interface scope; publish only a verified, attested snapshot.
- **Reusable IP and SoC integration:** package compact IP releases, restore them
  for further development, or import selected verified dependencies into a system.
- **One engineering interface:** use a consistent CLI, typed API, execution
  context, Task Results and reports across native tools and engineering domains.

<a name="engineering-workflow"></a>

## 🏗️ Engineering workflow

```mermaid
flowchart TD
    C[Configuration and engineering intent] --> S[Specification and testplan]
    S --> M[Reference model and model verification]
    M --> Q1[L1 qualification]
    Q1 --> R[CSR and RTL design]
    R --> V[Structural, functional and formal verification]
    V --> Q2[L2 qualification]
    Q1 --> P[Qualified IP library]
    Q2 --> P
    P --> I[SoC composition and interconnect]
    I --> SV[System verification]
    R -.-> L3[L3 synthesis and post-synthesis signoff]
    L3 -.-> L4[L4 implementation and post-implementation signoff]
    L4 -.-> L5[L5 physical signoff outside current policy]
```

Arrows describe engineering dependencies, not implicit CLI calls. Each stage
owns its inputs, operations, results and evidence. Qualification checks the
required records independently of the order in which the engineer produced them.

| Macro stage | Engineering responsibilities |
| --- | --- |
| Foundation | Toolchain discovery, workspace configuration and explicit vendor imports |
| Specification | Concept and technical specifications, requirements and testplan |
| Functional design and DV | Reference models in Python, C or GNU Octave; native model tests and reports |
| RTL design | Register banks, generated collateral, authored RTL, interface tops, source closure, structural graph and constraints |
| RTL DV | Lint, CDC/RDC, testbench, Cocotb simulation, coverage and formal verification |
| Core engineering records | Evidence, Trace, Qualification and Package across the lifecycle |
| SoC integration | Select verified IP releases, compose instances and address maps, generate TL-UL, RegIface, AXI4-Lite or AXI4 fabric and verify the resulting RTL |

<a name="qualification-levels"></a>

## 🛡️ Qualification levels

| Level | Engineering objective |
| --- | --- |
| **L1 — Functional contract** | Accepted specifications, reference models, executed tests and requirement traceability |
| **L2 — RTL** | L1 plus accepted RTL, structural checks and review, functional verification, coverage and required formal proofs |
| **L3 — Synthesis and post-synthesis signoff** | Mapped netlist, STA, vectorless power estimate, functional gate simulation, VCD-based power analysis and timing/power correlation; EQY optional |
| **L4 — Implementation and post-implementation signoff** | Physical implementation, extracted/routed timing and power analysis, switching-activity and VCD-based power analysis, and correlated timing/power path analysis |
| **L5 — Physical signoff** | Technology-specific final physical verification and signoff criteria |

See the [qualification architecture](docs/reference/12_trace_qualification_release_and_reporting.md#qualification-levels) for the
level boundaries and limitations. A lower-level attestation is not a higher-level
signoff; qualified IPs do not automatically qualify a system.

<a name="get-started"></a>

## 🚀 Get started

Use Linux or WSL with Git and `uv`. From the repository root:



```bash
uv sync --locked
source .venv/bin/activate
fx doctor --show
fx config --init --name demo --version 1.0.0 --ws workspace/demo
cd workspace/demo
fx config --validate
fx config --show
```

Doctor observes installed executables; it does not install EDA tools.
Config creates and accepts the initial project identity. Follow the
[installation guide](docs/01_installation.md) for native prerequisites and
[Workspace and Config](docs/03_workspace.md) for authored hardware settings.
The [Ethernet tutorial](docs/tutorials/01_ethernet.md) introduces project authoring
and qualification. Use a private release library while learning.

<a name="documentation"></a>

## 📚 Documentation

| Guide | Purpose |
| --- | --- |
| [Documentation index](docs/readme.md) | Choose a learning or development path |
| [Installation](docs/01_installation.md) | Pinned environment and tools |
| [Architecture](docs/02_architecture.md) | Engineering stages and software boundaries |
| [Workspace and Config](docs/03_workspace.md) | Project and command context |
| [Quickstart](docs/04_quickstart.md) | First executable results |
| [Reference](docs/reference/readme.md) | Public command contracts |
| [Tutorials](docs/tutorials/readme.md) | Five complete engineering projects |
| [Development](docs/development/readme.md) | Internals, tests, coding style and reporting |
| [Deployment](deploy/readme.md) | Containerized engineering environment and CI |
| [Tests](tests/readme.md) | Public stage contracts and native regressions |
| [Agents](agents/readme.md) | Reusable engineering knowledge and skills |

<a name="repository-and-development"></a>

## 🛠️ Repository and development

```text
src/flexsoc/          Stage implementation, interfaces and templates
hw/                   Released IPs and shared hardware
vendor/               External source dependencies
tests/                Unit, Integration, E2E and authored fixtures
docs/                 Reference, quickstarts, tutorials and E2E workflows
agents/               Profiles, knowledge and skills
deploy/               Containerized toolchain and CI inputs
```

```bash
make unit PYTEST_ARGS=--require-eda
make integration PYTEST_ARGS=--require-eda
make e2e PYTEST_ARGS=--require-eda
```

Authoring and native execution take place in isolated workspaces, never by
editing a sealed release. See [AGENTS.md](AGENTS.md) for the contributor contract
and [LICENCE](LICENCE) for licensing information. Imported sources retain their
respective notices and licenses.

<a name="supported-scope-and-next-steps"></a>

## 🧭 Supported scope and next steps

The active IP qualification policies cover L1–L4. L3 and L4 are scoped to a
selected interface and workload; they attest existing mapped or routed
engineering results, not full formal equivalence or foundry physical signoff.
SoC composition and shared RTL verification are available; system-specific
qualification and L5 physical signoff are not provided by the IP policy.
