# Evidence — engineering knowledge

## Engineering intent

An engineering claim must be supported by observations that actually address
its scope. A requirements-based functional test, a formal property, a lint
finding and a physical signoff check answer different questions. Neither a
successful process exit nor an existing output proves the intended behavior.
A reference model and a testplan describe independent aspects of correctness;
traceability relates those inputs to the checks and observed outcomes.

FlexSoC Evidence records file identity, not correctness. A stage owns its
technical prerequisites, execution, interpretation and produced files. Evidence
is shared by independent stages; absence of an unrelated record is not an
implicit prerequisite. Qualification alone applies explicit gate policies.

## Record semantics

Each stage owns `RUN/.fx/evidence/<stage>/evidence.json` and the adjacent
`evidence.sha256` seal. ACCEPTED describes authored inputs; RECORDED describes
actual used inputs and produced files. The file inventories are disjoint and
nonempty as a whole; ACCEPTED has no outputs. Paths are canonical run-relative
regular-file names, not symbolic links. SHA-256 fingerprints capture bytes, not
semantic intent or a complete external execution environment.

The seal detects record changes relative to the saved digest. It is not a
signature or protection against an actor who can rewrite both files. A
matching seal does not establish a valid schema or inventory. Missing records,
unsafe paths and malformed records must not be hidden or repaired by inspection.

## Freshness and integrity

- CLEAN / VERIFIED: recorded bytes and applicable current inventories match;
  the record is structurally valid and its seal matches. This is not PASS.
- STALE / VERIFIED: a recorded input or output changed or disappeared, or a
  relevant new source was not included in the snapshot. Report the changes.
- INVALID / CORRUPT: the record, seal, path or inventory cannot be reliably
  verified. Use the diagnostic; do not treat it as a valid result.
- MISSING: an explicitly requested record and seal are absent. Report the gap
  if relevant to the task. The general inventory discovers only existing record
  or seal paths, including orphaned halves as INVALID; it never invents
  missing stages or applies a qualification level.

Spec, Trace and model-review records include the complete visible recursive
Spec inventory, regardless of document format. Model, Model Tests, authored RTL
and RTL scenario inventories include relevant new source files. SoC model inventories include the actual composition and
imported model dependencies when consumed. Evidence does not propagate an
arbitrary global dependency graph; Traceability and Qualification interpret
actual dependencies. A failed test can have CLEAN Evidence. An earlier PASS
can be STALE. Only a new explicit owning-stage action can record a new snapshot.

## Methodological references

- [FlexSoC Evidence guide](../../../../docs/reference/01_lifecycle_and_evidence.md): actual record,
  inventory and inspection contract.
- [FlexSoC Lifecycle](../../../../docs/reference/01_lifecycle_and_evidence.md): stage ownership,
  explicit operations and qualification boundaries.
- [OpenTitan development stages](https://opentitan.org/book/doc/project_governance/development_stages.html): explicit maturity criteria and review gates; distinguish development progress from signoff.
- [OpenTitan DV methodology](https://opentitan.org/book/doc/contributing/dv/methodology/index.html): plan verification against the intended design behavior and review coverage of planned checks.
- [PULP Platform Bender](https://github.com/pulp-platform/bender): explicit source sets and reproducible dependency resolution; useful context for inventory completeness.

These references inform engineering methodology; they do not prescribe
FlexSoC record formats or qualification levels. Consult the implementation and
current help for actual behavior. Do not infer evidence from AI-generated code
or claims that have not been independently checked.
