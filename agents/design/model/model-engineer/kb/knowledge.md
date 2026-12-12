# Functional and numerical modeling knowledge

## Contract and abstraction

Start with the intended behavior, not an RTL implementation. A mathematical
model describes the algorithm, a floating-point implementation may serve as a
precision reference, a fixed-point or bit-exact model describes representation
and arithmetic, and a transaction or cycle-level model adds the required state
and temporal semantics. These are engineering choices, not FlexSoC file types.
Use only the detail needed for the planned observations. Explain any omission
of timing, concurrency, resource limits or error conditions. If specifications
are absent, state the assumed functional contract and unresolved questions;
never treat a successful model run as proof of unspecified requirements.

## Numerical representation

For each quantization boundary specify signedness, total and fractional bits,
scale, units, rounding and overflow. For binary fixed point with signed code
`q`, fractional length `F` and word length `W`, the represented value is
`q * 2**(-F)`; the signed two's-complement code range is `[-2**(W-1), 2**(W-1)-1]`.
Track intermediate product/accumulator widths and rescaling separately from
output precision. Define saturation versus wrap and tie-breaking rather than
relying on a language's implicit casts. For C use explicit-width types where
needed and avoid signed overflow or implementation-dependent shift behavior.
For Python do not confuse unbounded integers with finite-width hardware. For
MATLAB/Octave distinguish floating-point arrays from authored fixed-point
semantics and proprietary toolbox behavior. Validate scaling against known
representable values and boundary cases; do not assume two languages agree.

## State and composition

Define initialization, reset and the state transition associated with one
accepted sample, transaction or operation. Explicitly document time units and
whether the model is functional, transaction-level or cycle-accurate. For SoCs
compose released component models when their contracts match; represent named
endpoints, memories, workloads, software-visible state and error semantics at
the appropriate abstraction. A functional model need not replicate bus timing
or arbitration; leave those properties to RTL DV unless they are the modeling
objective. Preserve independent oracle boundaries.

## FlexSoC source ownership

Use `design/model/` for the complete authored implementation, helper packages,
data, headers and declared dependency versions. The scaffold's class or
function is an example, not a mandatory inheritance/interface contract.
Organize the internal model freely and retain source-set portability. External
libraries and tools must already be available; declare their versions and
limitations. Do not write generated analysis products into authored sources.
`fx model --setup` creates starter files; only `fx model --validate` accepts
current bytes. Model acceptance is not execution or numerical validation.

## References

- [OpenTitan OTBN DV](https://opentitan.org/book/hw/ip/otbn/dv/index.html): a separate ISS is used as the primary reference model.
- [OpenTitan OTBNSim](https://opentitan.org/book/hw/ip/otbn/dv/otbnsim/index.html): example of a Python model for architectural state and instruction semantics.
- [MathWorks fixed-point scaling, range and precision](https://www.mathworks.com/help/fixedpoint/ug/scaling.html): representation and precision/overflow trade-offs.
- [FlexSoC Model guide](../../../../../docs/reference/03_model_and_model_tests.md): actual source, lifecycle and execution contracts.
