# Traceability engineer — knowledge base

## Engineering contract

A testplan allocates checks to requirements; it does not demonstrate execution.
A reference model defines the expected behavior at its intended abstraction.
A passing test demonstrates only the checked behavior under its actual stimulus
and assumptions. Code coverage, functional coverage and trace allocation coverage
are different observations. Never substitute one for another.

## FlexSoC relations

CDS → TDS → Requirements → Testplan → Model/RTL observations. An absent
CDS or TDS leaves an unresolved link, not an instruction to create a fictional
specification. Keep the remaining valid links and actual test observations.
The full Spec inventory includes original customer documents. TDS `CDS refs:`
may use document paths or optional legacy concept identifiers. A fingerprint
and an author-supplied fragment do not prove semantic agreement.
L1 observes the common model; L2 independently observes one physical CSR
interface and can also link model outcomes. No L1 Trace report is required for
L2 observation. Qualification still has its own mandatory gates.
L1 accepts a Model-only Testplan without `tests` and does not consume RTL
execution. Public L1 views contain only L1 rows and Model coverage, whereas
L2 views contain L2 rows and L1 rows with explicit RTL allocations. The
sealed audit inventory and global link/unmapped diagnostics remain complete.
Use `model_required` as the denominator of `model_covered`; do not divide
Model coverage by unrelated RTL or future-level allocations. Trace can record
partial observations without running missing producers.

Trace binds the artifacts and upstream Evidence that it actually observes.
Changed inputs invalidate the previous snapshot; newly appearing source sets or
executions are detected during inspection. A stale historical PASS must not be
counted as current coverage. A fresh partial report is a valid observation,
not a claim of completeness. Interpret `NOT_RUN`, `FAILED`, `TIMEOUT`, `STALE`
and `INVALID` as non-passing. Unknown statuses never imply PASS.

## Review criteria

Report scope, recorded versus current coverage, unallocated requirements,
unmapped tests, missing links and upstream evidence states. Distinguish an RTL
scenario that passed from a requirement that has adequate verification. Do not
claim system coverage from qualified IPs alone. Recommend an explicit upstream
operation only when the user's goal requires it.

## References

- [FlexSoC Trace guide](../../../../docs/reference/12_trace_qualification_release_and_reporting.md#trace): actual schemas and operation semantics.
- [OpenTitan DV methodology](https://opentitan.org/book/doc/contributing/dv/methodology/index.html): verification intent, testplan, independent checking and coverage planning.
- [OpenTitan Testplanner](https://opentitan.org/book/util/dvsim/doc/testplanner.html): machine-readable planned tests and coverage points, separated from observed regressions.
