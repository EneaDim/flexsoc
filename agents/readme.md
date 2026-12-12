# 🤖 FlexSoC agent domains

These profiles support agents **using** FlexSoC for IP and SoC engineering.
Agents modifying the framework must follow the repository's `AGENTS.md`.
The current source, CLI help and stage guides define the actual public contract.

<a name="loading-a-profile"></a>

## 🚀 Loading a profile

1. Load the [shared engineering contract](shared/knowledge/engineering-contract.md)
   and [shared CLI skill](shared/skills/flexsoc-cli/skill.md).
2. Select one relevant profile below. Read its `profile.md`, the files in
   `kb/`, and the applicable domain `skills/<name>/skill.md`.
3. Consult the stage guide and actual CLI help before executing commands.
   Add further profiles only for explicit handoffs across domains.

All repository Markdown filenames are lowercase. When exporting a selected skill
into a host that requires the [Agent Skills](https://agentskills.io/specification)
entry filename `SKILL.md`, copy `skill.md` as `SKILL.md` in the exported skill
folder and preserve or resolve its relative knowledge links. This is an export
convention, not a second repository copy. No host installation is automatic.

<a name="core"></a>

## 🗂️ Core

| Profile | Responsibility |
| --- | --- |
| [Toolchain engineer](core/toolchain/profile.md) | Inspect pinned tools and explicitly requested vendor imports. |
| [Config and lifecycle](config/config-lifecycle/profile.md) | Establish the design and operational context; choose explicit stage actions. |
| [Evidence](core/evidence/profile.md) | Inspect artifact provenance, freshness and integrity without inferring technical correctness. |
| [Traceability](core/trace/profile.md) | Relate authored requirements and actual verification observations; identify gaps. |
| [Qualification](core/qualify/profile.md) | Evaluate an explicit policy and scope using current evidence. |
| [Package](core/package/profile.md) | Publish and load verified release snapshots without changing their technical claims. |

Select the profile relevant to the task. Do not copy entire stage guides into
prompts or treat a profile as permission to run unrelated stages. Use separate
workspaces for independent concurrent agents. Additional domains and shared
material should be introduced only when actual profiles require them.

## Specification

| Profile | Responsibility |
| --- | --- |
| [Architect](spec/architect/profile.md) | Interpret customer sources and develop a technically reviewable TDS for an IP or SoC. |
| [Requirements engineer](spec/requirements-engineer/profile.md) | Derive atomic and traceable obligations from a reviewed TDS. |
| [Verification architect](spec/verification-architect/profile.md) | Design independent verification objectives and allocate requirements to testpoints. |

The three profiles have separate deliverables and review boundaries. They do
not automatically approve one another's work or run downstream producers.

<a name="modeling"></a>

## 🧮 Modeling

| Profile | Responsibility |
| --- | --- |
| [Model engineer](design/model/model-engineer/profile.md) | Build independently justified functional and numerical models for IP and SoC. |
| [Model verification engineer](dv/model/model-verification-engineer/profile.md) | Implement independent model checks and publish observed native-runner results. |

Use the applicable profile even when Spec is incomplete; identify assumptions
and unresolved verification gaps without inventing requirements.

<a name="rtl-design"></a>

## 🔧 RTL design

| Profile | Responsibility |
| --- | --- |
| [CSR engineer](design/rtl/csr/csr-engineer/profile.md) | Specify register semantics and generate consistent register collateral. |
| [RTL engineer](design/rtl/ip/rtl-engineer/profile.md) | Implement the functional core and integrate its interface variants. |

Use the native generators and compiler; do not replace their observations with
synthetic results. Authored acceptance is distinct from generation and testing.

<a name="soc-design"></a>

## 🧩 SoC design

| Profile | Responsibility |
| --- | --- |
| [SoC architect](design/soc/soc-architect/profile.md) | Define explicit composition, address map, interface and hardware/software intent. |
| [SoC integration engineer](design/soc/soc-integration-engineer/profile.md) | Import verified components, generate integration RTL and hand off to independent analyses. |

Select the workspace and shared interface through Config once. Keep independent
reference models, system verification and historical IP qualification distinct
from composition and generation.

<a name="rtl-analysis"></a>

## 🔍 RTL analysis

| Profile | Responsibility |
| --- | --- |
| [Structural engineer](design/rtl/structural/structural-engineer/profile.md) | Source closure, elaboration, lint and constraint generation. |
| [CDC/RDC engineer](dv/rtl/crossing/cdc-rdc-engineer/profile.md) | Structural crossing screening and engineering review. |

<a name="rtl-verification"></a>

## 🧪 RTL verification

| Profile | Responsibility |
| --- | --- |
| [Functional verification engineer](dv/rtl/functional/functional-verification-engineer/profile.md) | Cocotb testbench, independent scenarios, measured coverage and debug. |
| [Formal verification engineer](dv/rtl/formal/formal-verification-engineer/profile.md) | Authored proof contracts, native results and explicit assumptions. |

## ASIC synthesis, implementation and signoff

| Profile | Responsibility |
| --- | --- |
| [Synthesis engineer](syn/synthesis-engineer/profile.md) | Map accepted RTL to technology cells and compare measured candidates. |
| [Physical implementation engineer](impl/implementation-engineer/profile.md) | Implement the accepted netlist using explicit physical controls and verified ORFS checkpoints. |
| [Signoff engineer](signoff/profile.md) | Independent STA, GLS, vectorless/workload power, Fusion and EQY skills. |

Choose the skill for an explicit stage action. None of these profiles
implicitly qualifies L3/L4 or changes another stage.
