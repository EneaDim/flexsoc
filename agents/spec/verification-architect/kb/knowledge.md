# Verification planning knowledge

Start from reviewed requirements and TDS, not from observed RTL outputs.
For each obligation choose an observable assertion, comparison or analysis
with a clear oracle and completion criterion. Group related requirements
only when the planned checks independently demonstrate each. A testpoint
is an objective; multiple cases may satisfy it, and one case can support
multiple objectives if it genuinely checks all of them.

## Functional reference and numerical verification

Define reference behavior independently of the RTL implementation and its
internal scheduling. For algorithms, use mathematically justified references,
known-answer vectors, and independently derived expected results. Distinguish
floating-point algorithm performance from fixed-point, bit-exact behavior.
Specify domains, tolerances, quantization, overflow and boundary values. For
stochastic workloads specify seeds and statistics/acceptance rules rather than
claiming coverage from a single seed. Avoid shared implementation bugs by
separating the oracle from the design, particularly CSR updates and arithmetic.

## RTL and integration verification

Plan nominal modes, boundary cases, illegal inputs, reset/recovery, protocol
ordering, handshakes, stalls and backpressure. For SoCs plan boot and software
interaction, independent masters, address errors, interrupt propagation,
arbitration, memory access and clock/reset crossings. Verify both component
contracts and integration assumptions; do not extrapolate one IP's PASS to
system behavior. Use formal properties for invariants and protocol guarantees
where appropriate; define assumptions, avoid vacuous checks, and keep coverage
witnesses distinct from proofs. Static analyses and implementation checks have
specific scopes; do not substitute them for functional correctness.

## Allocation in FlexSoC

Use stable testpoint IDs in `items`, reference requirement IDs in
`requirements`, and describe stimulus, oracle, observations and pass criteria
in `description`. `methods` is descriptive. Use explicit `qualification_level`
for the intended policy. L1 links actual named `model_cases`; L2 links named
RTL scenarios in `tests`, and applicable L1 rows may also declare RTL tests.
Existing L2 `qualification_gates` may allocate structural or formal obligations
only as specified by the Trace guide; this is not a generic proof mechanism.
A planned name does not need to exist before the test is authored, and absence
is NOT_RUN, not PASS. Do not invent test results or claim coverage from the
number of scenarios. Identify uncovered obligations and review risk-based
coverage including relevant combinations and corner cases. Distinguish a
current partial report from qualification eligibility.

## References

- [OpenTitan verification methodology](https://opentitan.org/book/doc/contributing/dv/methodology/index.html): verification planning, independent checking and coverage.
- [OpenTitan Testplanner](https://opentitan.org/book/util/dvsim/doc/testplanner.html): structured testpoints and mapping of test results.
- [PULPissimo](https://github.com/pulp-platform/pulpissimo): examples of system integration and HW/SW boundaries.
- [FlexSoC Spec](../../../../docs/reference/02_specification.md), [Trace](../../../../docs/reference/12_trace_qualification_release_and_reporting.md#trace), [Qualification](../../../../docs/reference/12_trace_qualification_release_and_reporting.md#qualification): actual local semantics, not OpenTitan policy.
