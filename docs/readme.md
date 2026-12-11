# 📚 FlexSoC documentation

Develop, verify and reuse ASIC IPs and SoCs from one CLI.

## Start here

1. [Install and check the tools](quickstart/installation.md).
2. [Develop and release an IP](tutorials/ip.md).
3. [Build and verify a SoC](tutorials/soc.md).

Use `fx -h` and `fx <stage> -h` for command options. The sections below are
reference material; you do not need to read them in order.

<a name="architecture-and-usage"></a>

## 🏗️ Architecture and usage

- [Architecture](architecture/readme.md), [execution](architecture/execution.md), [lifecycle](architecture/lifecycle.md)
- [Testing](architecture/testing.md), [reporting](architecture/reporting.md), [stage Result semantics](stages/readme.md)
- [Workspace](workspace/readme.md), [CLI options](workspace/cli-rendering.md), [regression](workspace/regression.md)
- [Doctor](doctor/readme.md), [Vendor](vendor/readme.md), [Config](config/readme.md)
- [Specification](spec/readme.md)

<a name="core"></a>

## 🗂️ Core

[Core overview](core/readme.md) · [Evidence](core/evidence/readme.md) · [Trace](core/trace/readme.md) · [Qualification](core/qualify/readme.md) · [Qualification levels](core/qualify/levels.md) · [Package](core/package/readme.md)

<a name="design"></a>

## 🛠️ Design

[Design overview](design/readme.md) · [Model](design/model/readme.md) · [RTL](design/rtl/readme.md) · [FSM](design/rtl/fsm/readme.md) · [CSR](design/rtl/csr/readme.md) · [IP](design/rtl/ip/readme.md) · [Filelist](design/rtl/flist/readme.md) · [Graph](design/rtl/graph/readme.md) · [SDC](design/rtl/sdc/readme.md) · [SoC](design/soc/readme.md)

<a name="verification"></a>

## 🧪 Verification

[DV overview](dv/readme.md) · [MTest](dv/model/readme.md) · [RTL DV](dv/rtl/readme.md) · [Lint](dv/rtl/lint/readme.md) · [CDC](dv/rtl/cdc/readme.md) · [RDC](dv/rtl/rdc/readme.md) · [TB](dv/rtl/functional/tb.md) · [RTest](dv/rtl/functional/readme.md) · [Coverage](dv/rtl/functional/coverage.md) · [Formal](dv/rtl/formal/readme.md)

<a name="workflows-and-development"></a>

## 🎓 Workflows and development

- [Quickstarts](quickstart/readme.md) — obtain a first working result.
- [Tutorials](tutorials/readme.md) — Two complete practical workflows, with engineering references.
- [End-to-end workflows](e2e/readme.md) — complete IP and SoC projects from intent to verified handover.
- [IP runner](../scripts/readme.md) and [regression guide](../tests/readme.md).
- [Agent profiles and skills](../agents/readme.md); framework contributors follow [AGENTS.md](../AGENTS.md).

System qualification, synthesis, implementation and physical signoff are not
implied by IP L2 or structural analysis. All claims must be grounded in actual
recorded results and current Evidence.

- [Container deployment and CI](../deploy/readme.md).

## ASIC implementation

[PDK](core/pdk/readme.md) · [Synthesis](syn/readme.md) · [Implementation](impl/readme.md) ·
[Signoff](signoff/readme.md) · [ASIC IP workflow](e2e/ip/asic.md).
