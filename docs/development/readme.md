<a name="development-guide"></a>

# 🛠️ Development guide

**Maintain and extend the framework without weakening its engineering contracts.**

These chapters are for contributors maintaining FlexSoC, rather than users running a design workflow. Follow [AGENTS.md](../../AGENTS.md) for the permanent engineering contract.

## 🧭 Contributor reading path

| Guide | Responsibility |
| --- | --- |
| [01. Execution and object ownership](01_execution.md) | CLI, API, Executor, Task and Results. |
| [02. Testing and regression](02_testing_and_regression.md) | Test levels, clean campaigns and native ASIC regression. |
| [03. RTL coding style](03_rtl_coding_style.md) | Authored SystemVerilog conventions. |
| [04. Reporting](04_reporting.md) | Presentation, review bundles and result contracts. |

> [!IMPORTANT]
> Preserve independent stage ownership, use real native observations, and keep tests portable between native and container environments.

For user-facing technical contracts consult the [reference](../reference/readme.md); for complete projects use the [tutorials](../tutorials/readme.md).
