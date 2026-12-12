# Qualification engineer — knowledge base

## Engineering contract

Qualification is a scoped engineering decision, not an assertion that the
hardware is bug-free. A missing optional artifact is a gap during standalone
development. A missing mandatory gate blocks only the requested qualification.
A cryptographic digest identifies bytes; it does not establish semantic
correctness, authorship, functional completeness or physical signoff.

## FlexSoC policy

L1 requires current accepted Config, Spec, Model, Model Tests acceptance,
recorded passing Model Tests and current Trace with complete mandatory L1
allocations. L2 adds current scoped L1 and the existing per-interface RTL,
structural analysis, review, CSR formal, functional Trace and coverage gates.
See the canonical qualification guide for the full gate list and exceptions.
L3 and L4 use the shared scoped ASIC qualification policy for mapped and routed
results, respectively, with one interface and workload. Absent EQY is optional;
failed or invalid existing EQY is not waived. L4 requires current physical
artifacts and passing post-route setup and hold. L5 and system-specific qualification are not provided.
See the [qualification levels](../../../../docs/reference/12_trace_qualification_release_and_reporting.md#qualification-levels) for
the engineering boundaries; never infer a higher-level signoff.
A successful L2 is not STA or physical signoff. Unselected interfaces are out
of scope. Never silently reinterpret scope or make a failed gate optional.

Only explicit `qualify --run` evaluates and records a decision. A failed gate
set produces a diagnostic decision and no qualified seal; `--run` has nonzero
exit status. Read-only inspection returns NOT_RUN if absent, INVALID for an
invalid decision and STALE if a qualified snapshot is no longer applicable.
L1 publication inventory is the closure of the required verified records, not
a recursive copy of incidental files. L2 also binds the native provenance and
policy identity. Tool changes or trace-policy changes may invalidate a current
attestation even when the original release is intact.

## References

- [FlexSoC Qualification](../../../../docs/reference/12_trace_qualification_release_and_reporting.md#qualification): normative L1–L4 scope and gates.
- [OpenTitan Hardware Development Stages](https://opentitan.org/book/doc/project_governance/development_stages.html): explicit maturity criteria and regression after changes.
- [OpenTitan Signoff Checklist](https://opentitan.org/book/doc/project_governance/checklist/index.html): engineering review and signoff criteria. FlexSoC L1/L2 are not OpenTitan signoff stages.
