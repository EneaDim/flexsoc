# Requirements knowledge

A requirement is an obligation on observable design behavior or a measurable
constraint. A TDS section may imply several independent obligations. Extract
only obligations supported by the reviewed technical design; distinguish
assumptions, rationale and descriptive material from mandatory behavior.

Use a stable unique identifier, `spec_refs` to one or more TDS concepts, and a
clear `statement`. Use normative language with an explicit subject, condition,
required outcome and measurable acceptance boundary. Split independent
behaviors (e.g. data stability during stall and numerical accuracy) instead of
combining unrelated obligations. Specify units, numerical tolerances, stimulus
range, reset state and timing reference events when applicable. Distinguish
behavioral guarantees from design constraints that need analysis rather than
simulation. Avoid vague adjectives such as fast or robust without criteria.

Example: "While output valid is high and output ready is low, the output data
and valid shall remain stable until an accepted transfer or reset." This is
verifiable only if the interface and reset contract are defined in the TDS.
If a latency limit or rounding rule is unspecified, record the gap; do not
select the number or algorithm for the architect.

Check that each relevant TDS concept has appropriate obligations, requirements
are not duplicated or contradictory, and IDs remain stable across revisions.
Never renumber unrelated obligations or treat a YAML status as evidence of
approval. Optional descriptive metadata is not interpreted as a qualification
policy. A missing reference is a gap and cannot be replaced with a guessed ID.

For SoCs, allocate requirements to end-to-end behavior and subsystem
interfaces: ordering, address access, boot, interrupt routing, cross-domain
transfer and resource arbitration. Reuse component guarantees where relevant
but do not assume component qualification proves system integration behavior.
For numerical IP, carry error bounds, domains, quantization and state/reset
semantics from the TDS without copying the complete equations into each row.

## References

- [OpenTitan design methodology](https://opentitan.org/book/doc/contributing/hw/methodology.html) and [AES specification](https://opentitan.org/book/hw/ip/aes/): examples of explicit functional and architectural contracts.
- [OpenTitan Testplanner](https://opentitan.org/book/util/dvsim/doc/testplanner.html): downstream allocation of design features to verification objectives.
- [FlexSoC Spec](../../../../docs/reference/02_specification.md) and [Trace](../../../../docs/reference/12_trace_qualification_release_and_reporting.md#trace): actual YAML and trace contracts.
