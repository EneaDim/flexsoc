# 📊 Coverage — evaluate exercise, not merely test count

Coverage answers a question about a defined universe: which requirements,
functional conditions or native code points have been exercised? These
universes differ. A single scenario can exercise many code points while
missing an important product requirement. Conversely a test can satisfy an
allocated requirement with uncovered defensive or parameter-specific logic.
Never translate a percentage of Verilator points into probability of design
correctness. A high percentage is not a proof.

## Lab: native coverage and trace

Use the actual successful instrumented runs in section 7 of the
[manual lifecycle](../../e2e/ip/lifecycle.md). Select a physical interface in
`itf`. Each `rtest --run --coverage` produces a native coverage database.
Coverage merges current, eligible databases; it does not launch a simulation.
Point types are those emitted by Verilator, not invented zeros for missing
types. DUT, TB and ambiguous/other sources are classified separately.

```bash
fx coverage --run --itf "$itf" --isolated
fx coverage --validate --itf "$itf" --isolated
fx coverage --summary --itf "$itf" --isolated
fx coverage --debug --uncovered --itf "$itf" --isolated
fx trace --show --level L2 --itf "$itf" --isolated
```

Examine line, toggle and any recorded branch/expression points in the
actual result. Find an uncovered point and categorize it: missing stimulus,
parameter scope, unreachable condition, defensive behavior, or unresolved
ownership. Do not suppress an uncovered point solely to improve the number.
Design a scenario for a real missing verification objective, allocate its
requirement if appropriate, accept the edited sources, rerun affected tests,
merge coverage and record Trace again. Changing a scenario or RTL may
invalidate more than one previously eligible database.

## Acceptance

The L2 policy requires current verified measured coverage across the authored
scenario inventory; it does not invent a universal percentage threshold.
Compare the full set of actual scenario results and requirement allocations,
not just the aggregate number. Report the denominator, scope, point types,
configuration and tool version with any measured value. Use the
[Coverage reference](../../dv/rtl/functional/coverage.md) and
[Trace](../../core/trace/readme.md) for precise eligibility and stored artifacts.
