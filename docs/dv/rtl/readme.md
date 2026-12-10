# 🧪 RTL verification

Independent public stages share Filelist, Graph, Configuration and Evidence.

| Stage | Guide |
| --- | --- |
| Lint | [Native diagnostic analysis](lint/readme.md) |
| CDC | [Clock domain screening and review](cdc/readme.md) |
| RDC | [Reset domain screening and review](rdc/readme.md) |
| TB | [Generic IP/SoC harness](functional/tb.md) |
| RTest | [Functional verification](functional/readme.md) |
| Coverage | [Measured instrumented coverage](functional/coverage.md) |
| Formal | [Native proof planning and acceptance](formal/readme.md) |


Python authored scenarios are the source of truth for driving and checking.
Start with the [scenario authoring tutorial](functional/scenario_tutorial.md) and
`fx rtest --show --interfaces` to inspect logical payload keys. See [RTL Tests](functional/readme.md) and [Cocotb TB](functional/tb.md).

Every test exports `build(seed=1)` returning a Scenario with static CONFIG,
inputs, expected data and a native async sequence using the shared TestContext.
The generated TB explicitly assembles its drivers, sinks, passive monitors and
scoreboard. Cocotb drives and checks the actual DUT; vectors and control traces
are produced as artifacts, not as an intermediate execution language.

The backend uses a single public path:
CLI → API → LocalExecutor → Task → Result → CLI, with SHA-256 Evidence.
`fx rtest --validate` builds and accepts authored scenarios; `fx tb` creates
and accepts structural sources; `fx rtest --run --itf INTERFACE --test NAME`
executes the actual simulator.

Single, Multi and Ethernet share the same generic runtime. Ethernet supplies
authored PHY/packet-level scenarios; its real-tool E2E must pass before claiming
functional closure. [Coverage](functional/coverage.md) consumes only recorded instrumented
RTL results and never runs simulations.

See [RTL results and HTML reporting](functional/results.md) for functional counters, artifact sizes,
persistent options, XML, and browser inspection.

See [generated Python CSR access](functional/csr_access.md) for field encoding, bank binding,
real bus operations and scoreboard readback.
