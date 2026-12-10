# 🔗 Traceability — Spec to executed Model and RTL Tests

Trace links authored allocations to **observed** test outcomes. It never runs
Model Tests, RTL simulation, formal proofs or qualification, and does not
modify specifications. A declared test is not a passing execution.

```mermaid
flowchart TD
  CDS[CDS] --> TDS[TDS] --> REQ[Requirements] --> TP[Testplan]
  TP --> MT[Model Tests]
  TP --> RT[RTL Tests per interface]
  MT --> L1[Trace L1]
  TP --> L1
  L1 --> Q1[Qualification L1]
  TP --> L2[Trace L2 per interface]
  MT --> L2
  RT --> L2
  L2 --> Q2[Qualification L2]
  Q1 --> Q2
```

## L1 — after Model Tests

```bash
fx mtest --run
fx trace --run --level L1
fx trace --summary --level L1
fx trace --show --level L1
fx qualify --run --level L1
```

L1 is common to all transports. Trace inherits the runtime level and, for
L2, the selected interface. Use `fx config --level L1` to return to L1.
Trace reads each available Spec document independently and the current sealed
Model Tests execution. It records `.flexsoc/trace/summary.json` and Evidence
under `.flexsoc/evidence/trace/`. The report retains existing rows and adds
explicit diagnostics for incomplete or invalid observations.

Missing documents and unresolved references are reported as gaps; available
links and test outcomes remain visible. Missing execution is NOT_RUN, obsolete
execution is STALE and invalid execution is INVALID. Only explicit current
PASS cases count as covered. An absent saved Trace is NOT_RUN during inspection.

## L2 — after RTL Tests

After completing the authored `rtest` scenarios for the selected interface:

```bash
fx trace --run --level L2 --itf reg_iface
fx trace --summary --level L2 --itf reg_iface
fx trace --show --level L2 --itf reg_iface
fx trace --show --level L2 --itf reg_iface --json
```

L2 needs one physical interface (`reg_iface`, `tlul`, or `axi_lite`), explicit
or remembered. It reads authored allocations and Model observations independently
of any saved L1 Trace, as well as the RTL scenario inventory, scenario
and testbench acceptance Evidence, and sealed per-scenario execution records.
A PASS requires the correct interface/scenario identity, current accepted
sources, successful execution, positive `checks_executed` and zero
`checks_failed`. Missing or unverified allocations are not counted as coverage.
The report includes the available specification/model links and adds `rtl_results` per Testplan item,
all authored scenario outcomes, unmapped RTL scenario names, and issues.

| Observation | RTL result |
| --- | --- |
| No accepted/current execution available because it has not been recorded | NOT_RUN |
| Current successful execution with actual checks | PASS |
| Recorded simulation failure | FAILED |
| Recorded simulation timeout | TIMEOUT |
| Source/input Evidence no longer current | STALE |
| Corrupt/unsealed result, wrong identity, or invalid/zero check counts | INVALID |

`--run` records even incomplete or failed link observations for diagnosis.
`CLEAN` means the recorded snapshot is current, **not** that all tests passed.
`--summary` reports required RTL allocations covered, scenario states and
issues; `--show` adds requirement-level links and observed Model/RTL outcomes.
Both views are read-only and can detect new documents, sources, scenarios or
execution records that were absent when the report was generated. They do not
execute tests. Stale or invalid reports have zero **current** covered allocations;
their historical rows remain available for diagnosis.
After a new execution or an input change, explicitly rerun Trace L2.

| Level | Report under RUN | Evidence under RUN/.flexsoc/evidence |
| --- | --- | --- |
| L1 | `.flexsoc/trace/summary.json` | `trace/` |
| L2 | `.flexsoc/trace/L2/<interface>/summary.json` | `trace_l2/<interface>/` |

Separate records keep new RTL evidence from changing the L1 attestation.
Both levels record the full visible recursive Spec inventory (including opaque
customer documents) and upstream artifact closure. TDS `CDS refs:` may use
customer paths with optional author-supplied fragments; only file existence
and fingerprints are checked, not document semantics. The closure includes
the applicable Evidence records and seals. L2 also records its own
RTL observations, not the L1 report. Legacy Trace reports can be STALE under
the revised observation contract; refresh them explicitly. For an
all-interface release, explicitly run Trace L2 for each of the three buses.
`--itf all` is a qualification scope, not a Trace producer scope.

## Qualification boundary

Qualification L1 still requires passing L1 model allocations. Qualification
L2 requires a current, verified Trace L2 for each selected interface, all
actual authored scenarios passing, every functional L2 allocation with passing RTL scenarios, and passing RTL
results for any L1 items that declare RTL tests.
L1-only items with no RTL allocation and items allocated to L3–L5 are not
invented RTL obligations. Unmapped executed RTL scenarios remain visible;
qualification still requires the whole authored scenario inventory to pass.
An L2 Testplan item may explicitly declare `qualification_gates`, a non-empty
list of existing mandatory interface-scoped gate identifiers: `graph`, `sdc`,
`lint`, `cdc`, `rdc`, `formal`, `functional`, `coverage`. Unknown or duplicate
identifiers and allocations outside L2 are rejected. An item without RTL tests
and without such an allocation still blocks functional Trace. When both are
present the RTL tests remain mandatory. Trace reports gate-allocated rows as
`DEFERRED_TO_QUALIFICATION`, outside the RTL-only coverage numerator and
(when no RTL tests are declared) denominator. No producer or acceptance is
invoked. Qualification evaluates the existing gates independently and records
an additional outcome for each allocated item (`PASS`, `PASS_REVIEWED`, or
`FAIL`). Neither a self-reference to Qualification nor arbitrary gate names
are permitted. See [Qualification](../qualify/readme.md).

## Invariants

| Observation | Required consequence |
| --- | --- |
| Missing optional artifact | Report a gap; retain available independent observations |
| Obsolete upstream execution | No current coverage from that execution |
| Unknown testcase outcome | Never PASS |
| Recorded report is altered or invalid | No current coverage; report integrity separately |
| New dependency appears | Saved observation is STALE until explicitly refreshed |
| Current incomplete report | May be CLEAN but does not imply qualification |

See the [Traceability agent profile](../../../agents/core/trace/profile.md).

`Trace` correlates recorded Model and RTL results and authored allocations;
TraceTask alone publishes a new trace report. Qualification consumes the
existing trace and checks its seal, not a hidden Trace producer.
