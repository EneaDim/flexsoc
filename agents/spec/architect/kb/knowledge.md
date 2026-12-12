# Technical specification knowledge

## Interpret product intent

Read every relevant customer document, including tables, diagrams, footnotes,
operating conditions and revision information. Preserve originals. Distinguish
mandatory behavior, constraints, preferences and background information.
Extract a source locator for each significant design decision. Reconcile
consistent statements; expose incompatible units, limits or revisions as open
questions instead of choosing one silently. Absence of a target is not a target
of zero or permission to invent one.

## Design the functional contract first

Define input/output domains, modes, initialization, ordering and observable
state transitions. Specify algorithms with equations, variable definitions,
initial conditions and boundary conditions. Distinguish mathematical intent,
finite precision behavior and microarchitectural scheduling. For a signed
fixed-point format with W total bits and F fractional bits, the value is the
signed integer code times 2^-F; range is [-2^(W-F-1), 2^(W-F-1)-2^-F]. State
rounding, saturation/wrap, intermediate widths and accumulator growth;
derive worst-case bounds or quantify error against explicit workload targets.
Never infer bit accuracy from a floating-point example alone.

## Select an architecture

Decompose the design into datapath/control or system subsystems with named
responsibilities and dataflow. Compare feasible alternatives using explicit
assumptions about latency, initiation interval, bandwidth, storage, energy and
area. A target is not a measured result. Separate protocol-level acceptance
and completion events from implementation scheduling; state the effect of
backpressure, arbitration, buffering and reset. In a SoC identify masters,
slaves, address map, interrupt routing, boot and HW/SW responsibilities,
clock/reset ownership and access restrictions. Distinguish a generated
configuration or CSR schema from its documented semantics; do not duplicate
machine-readable definitions. For multi-clock designs describe asynchronous
boundaries and their required transfer guarantees rather than assuming a
synchronizer makes a multi-bit transaction coherent.

## Reviewability and source links

Use the TDS scaffold as a guide, not a mandatory checklist. State alternatives,
assumptions, trade-offs, limitations and unresolved choices. Assign stable
`TDS-xxx` headings to reviewable concepts. Within each, use `CDS refs:` followed
by existing `CDS-xxx` identifiers or paths relative to `spec/`, optionally with
an author-supplied fragment. File existence and hashes prove provenance only;
explain the semantic mapping in prose. For algorithms, outline independently
observable outputs and tolerances without implementing the reference model.
Deliver the proposed TDS for explicit engineering review before downstream
requirements are treated as baselined. `fx spec --validate` accepts bytes, not
architecture quality or approval.

## References and limits

- [OpenTitan AES theory of operation](https://opentitan.org/book/hw/ip/aes/doc/theory_of_operation.html): example of algorithm, architectural rationale and trade-offs.
- [OpenTitan hardware design methodology](https://opentitan.org/book/doc/contributing/hw/methodology.html): clock domains and design discipline.
- [Earl Grey top-level design](https://opentitan.org/book/hw/top_earlgrey/doc/design/index.html): example of chip-level subsystem and integration documentation.
- [PULPissimo](https://github.com/pulp-platform/pulpissimo): example of modular SoC/HW-SW architecture.
- [FlexSoC Spec](../../../../docs/reference/02_specification.md): actual file, reference and acceptance contract.

Use external designs as methodology references, not authority to change the
customer's requirements or import an unrequested architecture. Document
unverified calculations and decisions honestly.
