# Implementation (`fx impl`)

Consume the current recorded synthesis netlist and accepted timing intent.
The native ORFS flow owns floorplanning, placement, CTS, routing, extraction
and layout output. It does not silently synthesize the original RTL again.

```bash
fx impl -h
fx impl --setup --itf tlul
# Edit impl/tlul/settings.json in the workspace.
fx impl --validate --itf tlul
fx impl --run --itf tlul
fx impl --show --itf tlul
```

The scaffold selects core utilization, placement density, hold margin,
slew/capacitance margins and build jobs. Technology is inherited from the
accepted [PDK selection](../core/pdk/readme.md), shared with synthesis and signoff. The first target is a single standard-cell
technology without hard macros. The generated `config.mk` supplies
`SYNTH_NETLIST_FILES` and `SDC_FILE` to ORFS.

A successful native finish must produce nonempty `6_final.v`, `6_final.sdc`,
`6_final.spef`, `6_final.odb`, `6_final.gds`. See `--show --json` for actual
paths in the attempt's native `results`, `reports` and `logs` directories.
The GDS is not physical-signoff evidence.

The attempt directory is keyed by accepted inputs and external content hashes.
A recorded failed attempt can resume native Make checkpoints if the inputs
and recorded output files have not changed. Changed inputs start a different
attempt. An abruptly interrupted, unrecorded attempt is not trusted: inspect
and move that directory aside explicitly before retrying. Do not edit the
native checkpoints in place. Successful current results are reused.

Continue with [post-implementation Signoff](../signoff/readme.md).
