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
    Q2 -.-> L3[L3 synthesis and post-synthesis signoff]
    L3 -.-> L4[L4 implementation and post-implementation signoff]
    L4 -.-> L5[L5 physical signoff]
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
| **L3 — Synthesis and post-synthesis signoff** | Synthesis, equivalence, STA, switching-activity-based power estimation, simulation-VCD-based power analysis and correlated timing/power path analysis |
| **L4 — Implementation and post-implementation signoff** | Physical implementation, extracted/routed timing and power analysis, switching-activity and VCD-based power analysis, and correlated timing/power path analysis |
| **L5 — Physical signoff** | Technology-specific final physical verification and signoff criteria |

See the [qualification architecture](docs/core/qualify/levels.md) for the
level boundaries and limitations. A lower-level attestation is not a higher-level
signoff; qualified IPs do not automatically qualify a system.

<a name="get-started"></a>

## 🚀 Get started

Use Linux or WSL with Git and `uv`. From the repository root:

```bash
make setup
source .venv/bin/activate
fx -h
fx doctor --show
```

`make setup` installs the locked Python environment; Doctor inspects the native
EDA installation and reports version mismatches. It does not install EDA tools.

Try a complete L1 workflow in a fresh private workspace:

```bash
python scripts/run_ip_flow.py --profile gpio --flow l1 \
    --run workspace/gpio_l1 --library workspace/checkpoints
```

The runner invokes real `fx` commands, verifies the functional contract, saves
an L1 package and restores it into a separate workspace. Inspect the result:

```bash
fx qualify --show --level L1 --itf all \
    --ws workspace/gpio_l1_l1_reloaded --isolated
```

Use the [runner guide](scripts/readme.md) for L2, publication and restored
execution. For a manual command-by-command flow, follow the
[manual IP workflow](docs/e2e/ip/lifecycle.md). Use a private release library while
learning; publishing or replacing a shared IP release is an explicit action.

<a name="documentation"></a>

## 📚 Documentation

| Reference | What it explains |
| --- | --- |
| 📚 [Documentation index](docs/readme.md) | Stage reference and engineering guides |
| 🏗️ [Architecture](docs/architecture/readme.md) | CLI, API, Executor, Task and Result ownership |
| 🗂️ [Core engineering records](docs/core/readme.md) | Evidence, traceability, qualification and package integrity |
| 🛠️ [Design](docs/design/readme.md) | Reference models, CSR, RTL and SoC integration |
| 🧪 [Verification](docs/dv/readme.md) | Native model and RTL verification |
| 🚀 [Quickstarts](docs/quickstart/readme.md) | First executable results |
| 🎓 [Tutorials](docs/tutorials/readme.md) | ASIC engineering theory and practical labs |
| 🔄 [End-to-end workflows](docs/e2e/readme.md) | Complete IP and SoC engineering projects |
| 🐳 [Deployment](deploy/readme.md) | Containerized engineering environment and CI |
| 🧪 [Tests](tests/readme.md) | Public stage contracts and native regressions |
| 🤖 [Agents](agents/readme.md) | Reusable engineering knowledge and CLI skills |

<a name="repository-and-development"></a>

## 🛠️ Repository and development

```text
src/flexsoc/          Stage implementation, interfaces and templates
hw/                   Released IPs and shared hardware
vendor/               External source dependencies
scripts/run_ip_flow.py Reference IP workflow automation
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

The active IP qualification policies cover L1 and L2. SoC composition and
shared RTL verification are available; system-specific qualification is not
provided by the IP policy. L3–L5 define the engineering direction, not available
qualification commands or completed signoff. The next development area is L3.
