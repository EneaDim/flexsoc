# Controller — customer design specification

## CDS-001 — Command lifecycle

The controller accepts command, sleep, flush, execution and error events. It
exposes the current operating mode and registered status. Reset and restart
return to the reset mode; idle and error recovery must be predictable.
