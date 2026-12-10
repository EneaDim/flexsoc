# 🔍 Formal verification — properties, assumptions and reachability

Simulation samples traces. A formal proof explores the behavior of a specified
transition model under explicit environmental assumptions. An assertion
expresses an obligation; an assumption constrains permitted inputs or states;
a cover asks whether a target is reachable. These roles must not be conflated.
An overly restrictive assumption can make an assertion vacuously true, and a
bounded exploration without a counterexample is not necessarily an unbounded
proof. Understand the backend's actual proof mode, depth, time budget, status
and witness. A timeout is inconclusive, not PASS.

## Lab: CSR proof inventory

After section 6 of the [manual lifecycle](../../e2e/ip/lifecycle.md), use
section 8 with GPIO or RV Timer. Inspect the generated CSR proof plan and
accepted configuration. The required L2 scope covers register core, supported
transport and top connectivity, including proof and cover objectives. The
pinned native Yosys/Slang, SBY, solver and related tools must be available.
The proof source set is separate from the functional RTL filelist.

```bash
fx formal --show --scope csr --itf "$SCOPE" --isolated
fx formal --summary --scope csr --itf "$SCOPE" --require-eligible --isolated
```

Locate the native logs, generated proof configuration, assumptions and cover
witnesses. Explain the difference between proving accessibility of a legal
register address and proving the value of a functional timer counter for all
traces. The first is a required CSR proof objective; the second would need a
separate authored property and reviewed assumptions. A diagnostic unpinned
run is not eligible for qualification. Do not add assumptions just to suppress
a counterexample.

## Optional authored property exercise

The [Multi DSP E2E](../../e2e/ip/multi_clock_dsp.md) contains a separate
property example using the gearbox checker and bind files. Follow its
optional section in a separate run. Read the actual assertions and
assumptions; determine which state and inputs they cover and identify what
would falsify the property. Use `--scope ip` for the authored property target,
not as a substitute for `--scope csr`. Changing the accepted formal inputs
can invalidate an earlier proof snapshot; reverify required CSR targets
before any new qualification.

See the [Formal reference](../../dv/rtl/formal/readme.md) for supported modes,
source ownership, eligibility and native provenance. Formal L2 is not
post-synthesis equivalence or physical signoff.
