# Configurable Adaptive FIR Equalizer IP — Customer design specification

## Product context

This reference specification represents a hypothetical SoC customer's needs;
no external customer document or commercial commitment has been supplied.
The IP is a reusable, real-valued digital signal processing component for
communication receivers and embedded DSP accelerator subsystems. Its purpose
is to compensate for channel distortion and intersymbol interference or to act
as a software-programmable finite impulse response (FIR) filter. A system
integrator should be able to select a supported filter size, configure its
operating mode, exchange samples without data corruption and inspect the
processing state without knowing the internal arithmetic schedule.

The equalizer combines a filtering path with a blind coefficient adaptation
path. Constant modulus is the adaptation criterion, not the name of the entire
IP. It does not need a transmitted training sequence or a desired-sample
input. The current product scope is a single real baseband stream, not a
complex equalizer or a complete communications receiver.

## Operating concept

In programmable FIR mode, software loads the coefficients and disables
adaptation. The IP filters the stream with the selected coefficients until a
new configuration is committed. In blind equalization mode, the coefficient
vector evolves with the received signal, subject to a configurable energy gate.
The IP can also be disabled; enabling processing requires an explicit
configuration commit after reset. Input and output use flow control, so the
system must respect the ready/valid contract rather than assume a sample is
processed at every clock edge.

A typical integration sequence is reset, configure filter and adaptation,
commit, supply input samples, consume output samples, and request a coherent
status snapshot at a quiescent boundary. Changing configuration starts a new
filter epoch rather than silently mixing histories from two configurations.

## Functional and integration requirements

### CDS-001 — Autonomous equalization

The IP shall support blind adaptation to reduce distortion of a real
constant-modulus signal without access to the transmitted reference. It shall
also support a software-programmable, non-adaptive FIR operating mode.

### CDS-002 — Predictable numerical processing

Signed samples and coefficients shall have documented numerical formats and
ordering. The filter shall use deterministic rounding and saturation, including
for negative inputs and coefficients. The numerical reference shall define
what an accepted sample produces independent of the hardware clock rate.

### CDS-003 — Adaptation control and signal absence

The system shall be able to configure the adaptation rate and disable
adaptation. Low input energy shall inhibit gradient and coefficient updates
so that a quiet input does not drive uncontrolled coefficient changes.

### CDS-004 — Safe configuration boundaries

Configuration and coefficient changes shall be applied together at a
quiescent sample boundary. A change shall not corrupt a pending output or
combine old and new filter histories. The system shall be able to retrieve a
coherent view of the active state.

### CDS-005 — Lossless flow-controlled integration

The IP shall produce one ordered output for each accepted input sample in a
normal processing epoch. Temporary downstream backpressure shall not cause
accepted samples to be duplicated, lost or overwritten. The output shall
remain stable until consumed. The producer must obey input readiness.

### CDS-006 — Scalability and interface contract

The supported coefficient count, numerical formats, structural parameters,
software controls and reset behavior shall be documented. The same logical
register operations shall be accessible through the supported CSR transports.
The baseline shall support a bounded, explicitly defined configuration space;
no arbitrary numerical-width support is implied.

### CDS-007 — Diagnostics and restart

Software shall have access to coefficient and transaction telemetry and an
indication of rejected configuration commands. Reset and recommit shall
establish deterministic initial conditions, allowing independent processing
epochs to be reproduced.

### CDS-008 — Measurable acceptance

The reference design shall be evaluated against independently generated
stimulus, known-answer FIR examples, a specified blind equalization case and
cross-language numerical vectors. The bit-accurate reference shall be usable
as the oracle for hardware transactions. Numerical limits, stimulus conditions,
and test scope shall be stated in the technical specification.

## Integration envelope and quality expectations

| Aspect | Current reference product |
| --- | --- |
| Signal | One real signed input and one real signed output |
| Operation | Programmable FIR or blind CMA-based adaptation |
| Configuration | Runtime controls and initial taps; elaboration-time tap count |
| Flow control | Ready/valid on both sample streams |
| Clocking | One clock, active-low reset |
| CSR transport | Reg Interface, TL-UL or AXI-Lite wrapper |
| Resource trade-off | Folded arithmetic; finite transaction throughput |
| Numerical acceptance | Defined noiseless BPSK/ISI case, signed FIR and consistency checks |

A system architect must budget input rate, downstream stalls and the service
rate of the folded implementation. Physical frequency, area, power, latency
under arbitrary stalls and system-level receiver performance are not guaranteed
by numerical simulation or functional verification. The TDS gives the current
cycle-level contract and its verification limits.

## Product evolution (outside the current acceptance baseline)

Wider or configurable sample, coefficient and accumulator formats; additional
adaptation criteria; complex or multichannel filtering; parallel or pipelined
high-throughput variants; broader signal/noise/channel characterization; and
physical implementation targets are candidate extensions. They require their
own approved requirements, implementation and verification before being
advertised as supported configurations.
