# 📚 FlexSoC documentation

One architecture for IP and SoC development. Start with the actual CLI help
(`fx -h`, `fx <stage> -h`) and the applicable domain guide.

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

[Design overview](design/readme.md) · [Model](design/model/readme.md) · [RTL](design/rtl/readme.md) · [CSR](design/rtl/csr/readme.md) · [IP](design/rtl/ip/readme.md) · [Filelist](design/rtl/flist/readme.md) · [Graph](design/rtl/graph/readme.md) · [SDC](design/rtl/sdc/readme.md) · [SoC](design/soc/readme.md)

<a name="verification"></a>

## 🧪 Verification

[DV overview](dv/readme.md) · [MTest](dv/model/readme.md) · [RTL DV](dv/rtl/readme.md) · [Lint](dv/rtl/lint/readme.md) · [CDC](dv/rtl/cdc/readme.md) · [RDC](dv/rtl/rdc/readme.md) · [TB](dv/rtl/functional/tb.md) · [RTest](dv/rtl/functional/readme.md) · [Coverage](dv/rtl/functional/coverage.md) · [Formal](dv/rtl/formal/readme.md)

<a name="workflows-and-development"></a>

## 🎓 Workflows and development

- [Quickstarts](quickstart/readme.md) — obtain a first working result.
- [Tutorials](tutorials/readme.md) — ASIC design and verification principles with executable labs.
- [End-to-end workflows](e2e/readme.md) — complete IP and SoC projects from intent to verified handover.
- [IP runner](../scripts/readme.md) and [regression guide](../tests/readme.md).
- [Agent profiles and skills](../agents/readme.md); framework contributors follow [AGENTS.md](../AGENTS.md).

System qualification, synthesis, implementation and physical signoff are not
implied by IP L2 or structural analysis. All claims must be grounded in actual
recorded results and current Evidence.

- [Container deployment and CI](../deploy/readme.md).
