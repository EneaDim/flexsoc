# 🎓 Engineering tutorials

Learn the reasoning behind an ASIC design and verification flow. Each lesson
combines theory, a concrete authored source example, an executable lab and
questions to review before advancing. These tutorials explain **why** an
engineer chooses a contract, model, microarchitecture and verification
method; the [stage reference](../readme.md) defines exact command behavior.

Use [installation](../quickstart/installation.md) first. For a continuous IP
project, follow the [manual lifecycle](../e2e/ip/lifecycle.md) with the selected
[profile chapter](../e2e/readme.md). The lessons below reference its numbered
steps to share one tested procedure rather than duplicate it. Run the steps
in order in the same disposable lab; individual exercises that modify
inputs belong in a separate fresh lab. For a system use the SoC E2E guide.

| Lesson | Engineering outcome |
| --- | --- |
| 📋 [Specification and verification planning](specification/readme.md) | Derive testable obligations from product intent |
| 🧮 [Reference modeling and model DV](model/readme.md) | Construct independent numerical/functional oracles |
| 🔧 [CSR and RTL design](rtl/readme.md) | Translate intent into register contract and synchronous hardware |
| 🔀 [Structural verification](verification/structural.md) | Elaborate, constrain, lint and reason about clock/reset crossings |
| 🧪 [Functional verification](verification/functional.md) | Build stimulus, monitor, scoreboard and debug actual RTL |
| 📊 [Coverage](verification/coverage.md) | Evaluate measured exercise and requirement closure |
| 🔍 [Formal verification](verification/formal.md) | Define properties, assumptions, proofs and cover objectives |
| 🛡️ [Qualification and reuse](qualification/readme.md) | Evaluate scoped claims and preserve integrity across Save/Load |
| 🧩 [SoC integration](soc/readme.md) | Compose hardware and firmware and verify interactions |

Use real tools whenever a lesson needs native results. Missing tools, omitted
scenarios and incomplete reviews are not acceptance. Results depend on the
actual sources, parameters, tool versions and environment. These are engineering
learning objectives, not claims that a reader's execution has passed.
