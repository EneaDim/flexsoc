# Controller — technical design specification

## TDS-001 — State and output contract

CDS refs: CDS-001

The ten binary states use the order RESET, IDLE, WAIT_CMD, PREFETCH, EXECUTE,
WRITEBACK, FLUSH, ERROR, LOW_POWER, SHUTDOWN (codes 0–9). The first CSV row is
reset. TXT defines ordered single-bit guards. State and five outputs update
together at the rising edge; if no guard is true both hold. Asynchronous
active-low reset selects RESET and asserts only busy. The reference model is
independently authored; the FSM TXT/CSV is the RTL generator input, not a
model dependency.

## TDS-002 — Concurrent events

CDS refs: CDS-001

In IDLE, command has priority over sleep. Flush overrides command validity in
WAIT_CMD; error overrides execution completion in EXECUTE; fatal error
prevents recovery in ERROR. Writeback and flush choose WAIT_CMD if a command
is pending, otherwise IDLE. Each of the 16 declared directed transitions must
be exercised and its registered state and all status outputs checked.

## Integration assumptions

All 14 event inputs are launched in the `clk_i` domain, as declared in Config.
The active-low reset may assert asynchronously; the integrator must establish
safe release relative to `clk_i`. Native RDC findings remain open until that
external obligation has been reviewed.
