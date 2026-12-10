# 🛡️ Qualification, Evidence and reusable engineering snapshots

## Four different questions

| Record | Engineering question |
| --- | --- |
| Evidence | Which exact inputs and outputs were accepted or recorded? |
| Trace | Which requirement allocations have current observed verification? |
| Qualification | Which scoped engineering claim passes the mandatory policy? |
| Package | Can that attested snapshot be transferred and verified? |

A SHA-256 seal detects accidental changes, not malicious authorship and not
functional correctness. Evidence has independent state, freshness and integrity;
RECORDED/CLEAN/VERIFIED may describe a failed technical execution. Trace
allocates actual outcomes rather than assuming that a test declaration passed.
Qualification consumes the exact current gate inventory for its level and
interface selection. Package verifies and transfers a qualified snapshot; it
never creates a new qualification by running missing producers.

## Lab: L1 round-trip

Execute sections 1–4 of the [manual lifecycle](../../e2e/ip/lifecycle.md) for
GPIO (or [First IP](../../quickstart/first_ip.md) for the automated variant).
Read the actual Trace and qualification decisions before and after the Load.
Inspect `.flexsoc/evidence/`, `.flexsoc/trace/`, `.flexsoc/qualification/`
and the release manifest. The compact package stores logical paths and exact
file digests, including the native results required by the attestation. It
is not a self-contained toolchain. A loaded workspace contains real files
and can be edited. The original package must remain immutable.

```bash
fx evidence --summary --isolated
fx trace --show --level L1 --isolated
fx qualify --show --level L1 --itf "$SCOPE" --isolated
```

For the runner quickstart set `SCOPE=all`. Confirm `QUALIFIED` and the exact
scope. On the manual flow, proceed to L2 in the restored workspace without
regenerating L1. A separate library prevents an L1 package from occupying the
same release path as the L2 package.

## Lab: change impact

In a separate disposable L1-restored workspace, make a meaningful change to
an authored model input or expectation. Use `fx evidence --show --isolated`
and the qualification view before reacceptance. Observe the reported changed
fingerprints and dependent freshness. Reaccept the affected inputs, rerun the
real model tests and Trace, then evaluate Qualification again. Do not edit the
attestation, seal, manifest or old native log. If the new test fails, preserve
that outcome for diagnosis and do not publish. If the source is restored,
explicitly verify the current dependency closure.

## L2 and later levels

Finish sections 5–10 of the lifecycle only when the required gates are current
and passing. Structural review must be closed, all selected interface
scenarios must pass, measured coverage and Trace must be verified, and the
required CSR proof inventory must be eligible. A different interface scope,
parameterization or system environment can require new verification.
`HISTORICAL` Load is not a current qualification; investigate tool versions
and external fingerprints. A new execution in a restored workspace can make
the original attestation stale; the release remains immutable.

Read [Core](../../core/readme.md), [Evidence](../../core/evidence/readme.md),
[Trace](../../core/trace/readme.md), [Qualification](../../core/qualify/readme.md)
and [Package](../../core/package/readme.md). The [levels](../../core/qualify/levels.md)
distinguish L3 post-synthesis STA/power estimation, simulation-VCD power and
path correlation, L4 post-implementation analyses, and L5 physical signoff.
The tutorial demonstrates the implemented L1/L2 policies only.
