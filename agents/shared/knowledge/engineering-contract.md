# Shared engineering contract

The active source, [architecture](../../../docs/02_architecture.md),
[lifecycle](../../../docs/reference/01_lifecycle_and_evidence.md) and current CLI help
are the source of truth. The CLI is the public engineering interface, not an
instruction to execute an entire lifecycle implicitly.

- Config expresses authored intent; Graph records actual elaborated RTL.
  SDC and TB share structural clock/reset reconciliation, not inferred names.
- Acceptance, technical outcome, freshness, integrity and qualification are
  independent dimensions. CLEAN alone never proves correctness.
- A producer records observed native results; missing inputs and unavailable
  tools must remain visible. Never invent PASS, traces or test coverage.
- Work only in the explicitly selected workspace. Preserve authored sources,
  native logs and sealed releases. Review only authorized engineering decisions.
- Handoffs consist of the workspace or release identity, interface scope,
  recorded artifact paths, Evidence, actual outcomes and remaining obligations.
  Do not invoke downstream stages without explicit intent.

- Model-to-RTL replay is explicit: consume only a sealed passing vector at the
  requested case and seed; keep numerical and hardware timing checks separate.
- L3/L4 qualify one mapped/routed interface and workload; no absent EQY proof
  is implied, and L4 is not L5 foundry signoff.
- Prefer native measured diagnostics and existing shared APIs. Do not create
  parallel frameworks or duplicate stage contracts across profiles.

## Learning from engineering sessions

Domain knowledge records verified contracts and reproducible observations,
including the scope and conditions under which they hold. A diagnostic
hypothesis, a user preference, a native failure and a verified correction
are different kinds of information. Do not promote an unresolved hypothesis
or a passing command exit to a universal engineering fact.

The owning numbered reference remains authoritative for public contracts;
tutorials describe practical sequences. Domain `kb/knowledge.md` should
retain concise domain-specific reasoning and link to that contract. Skills
should encode an actionable, reviewed procedure with prerequisites,
diagnostics and stop conditions, not copy the full reference. Retain raw
logs and Evidence in their original workspaces; do not copy private paths,
secrets, generated outputs or transient status into permanent agent files.
