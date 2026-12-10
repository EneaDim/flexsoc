# Shared engineering contract

The active source, [architecture](../../../docs/architecture/readme.md),
[lifecycle](../../../docs/architecture/lifecycle.md) and current CLI help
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
