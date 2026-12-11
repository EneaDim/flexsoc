# Synthesis (`fx syn`)

Map the current RTL source closure to a technology netlist, then perform
pre-placement electrical repair. Synthesis does not implicitly execute RTL,
Filelist, SDC or Signoff.

```bash
fx pdk --setup --name nangate45
fx pdk --validate
fx syn -h
fx syn --setup --itf tlul
# Edit syn/tlul/settings.json in the workspace.
fx syn --validate --itf tlul
fx syn --run --itf tlul
fx syn --show --itf tlul
```

Inputs: recorded current Filelist, accepted SDC, accepted
[PDK](../core/pdk/readme.md) and authored synthesis settings. PDK owns the
mapping and repair Liberty, optional cell models, and driving/tie/buffer cells.
Synthesis settings select the ABC profile, jobs and integer specialization.
The specialization must agree with the selected DV Scenario. The ABC target
uses the fastest configured clock period (with the existing SDC default).
The baseline uses ideal clocks and no extracted interconnect.

The native flow uses the built-in Yosys 0.69 `read_slang` frontend (no plugin load), reset distribution preservation, Liberty
clock-gate mapping when applicable, ABC and OpenROAD repair in an ORFS
floorplan context. It records `raw.v`, `mapped.v`, `mapped.json`, scripts,
logs and the exact SDC consumed. `--show --json` exposes the recorded artifact
paths under `syn/<interface>/attempts/`. `GENERATED` is not a proof.

An unchanged successful result is reused. Changed accepted inputs create a
new attempt. A failed native command retains diagnostics; inspect the reason
and logs before correcting inputs and running again. Summary and Show never
execute a producer. Use [Signoff](../signoff/readme.md) next.
