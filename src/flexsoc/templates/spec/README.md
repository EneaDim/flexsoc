# Spec scaffolds

`fx spec --setup` creates missing canonical editable templates without accepting
Evidence. A customer document tree under `spec/cds/` takes the place of the
optional `cds.md` scaffold. Templates are guidance, not a required set of
technical sections; the customer source format is unrestricted. Requirements
and Testplan have commented examples, never active invented obligations.
`fx spec --validate` accepts the current authored inventory explicitly.
Complete authored examples live under `tests/fixtures/`.
