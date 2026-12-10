# 📋 From customer intent to a measurable verification contract

## Method

ASIC engineering begins with a product boundary: who uses the design, what
inputs and outputs exist, what operating envelope applies, and which behaviors
are deliberately excluded. Convert qualitative needs into measurable quantities
and explicit conditions. The CDS preserves customer intent; the TDS decides
architecture, data representation, timing, exceptional behavior and trade-offs.
A requirement is one testable obligation with a stable identity; a Testplan
item allocates one or more obligations to a method and a level, with independent
stimulus and expected behavior. Avoid both requirements that merely describe
implementation signals and tests that simply repeat the requirement wording.

```mermaid
flowchart LR
    C[Customer need] --> T[Technical decision]
    T --> R[Atomic obligation]
    R --> P[Verification allocation]
    P --> O[Observed test outcome]
    O --> Q[Scoped claim]
```

Traceability is bidirectional: an engineer can explain why a test exists and
which observation supports a requirement. An allocated but unexecuted test is
not evidence of conformance. Coverage of the requirement inventory is distinct
from code coverage. Freeze decisions with reviewed versioned sources; change
requests require impact analysis, not editing an old report.

## Lab: GPIO input filtering

Start the [manual lifecycle](../../e2e/ip/lifecycle.md) with GPIO and complete
sections 1–2. Open the [TDS](../../../tests/fixtures/gpio/spec/tds.md),
[requirements](../../../tests/fixtures/gpio/spec/requirements.yaml) and
[testplan](../../../tests/fixtures/gpio/spec/testplan.yaml). Follow TDS-003 →
GPIO-FILT-001 → GPIO-TP-002. The filter rejects short excursions and accepts
persistent input values per pin. The design decision is a sampled stability
counter, not a millisecond debounce promise. The testplan allocates
`input_filter` to model and RTL. Derive a passing stable input sequence and a
failing short excursion; include reset and disabled filtering. Identify which
checks require the actual synchronization path, which belong to the model,
and what the digital test cannot demonstrate about analog metastability.

```bash
fx spec --summary --isolated
fx spec --show --json --isolated
```

Check the real requirement and testpoint inventory. The accepted Spec means
the documents and their structure are accepted, not that any design works.
Continue through L1 model execution and Trace, then inspect the same allocation
in `fx trace --show --level L1 --isolated`. At L2 the selected interface's
actual test outcome must support the RTL allocation. Missing links, stale
results and unmapped cases must be investigated, not removed merely to pass.

## Review questions

Explain the difference between specifying a filter terminal count and
specifying its required behavior. What would change in the TDS, requirements,
model tests and RTL tests if the filter interval doubled? Which operating
conditions remain a system-level responsibility? For SoC specifications use
the same reasoning with composition, address ownership, interrupts, firmware
and end-to-end workloads, not only component requirements.

See the [Spec reference](../../spec/readme.md) for document forms, identifiers
and YAML schemas and [Trace reference](../../core/trace/readme.md) for actual
allocation rules.
