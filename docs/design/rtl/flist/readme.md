# 📂 RTL filelist — Slang dependency closure

`fx flist` resolves the ordered SystemVerilog closure of **one selected top**. The
source of truth is the actual selected RTL top, its source inputs and available
libraries. An authored IP core and CSR producer record are not required. It never
creates or rewrites those inputs.

## Operations

```bash
fx flist --run --itf reg_iface
fx flist --summary --itf reg_iface
fx flist --show --itf reg_iface
fx flist --show --itf reg_iface --json
fx flist --validate --itf reg_iface
```

Select `reg_iface`, `tlul`, `axi_lite` or `axi` with `fx config --itf` once.
Explicit `--itf` overrides the preference. Use `--force` with `--run` to
replace that variant. `--ws RUN` temporarily overrides the selected run;
`--project-root PATH` points at the FlexSoC repository and vendor libraries.

`--run` invokes real Slang and stores `rtl.f`, `rtl.f.json` and `slang.log` under
`RUN/design/rtl/interfaces/<itf>/flist/`. The filelist includes one top and its
resolved dependencies, never the other interface tops. The configured
core entry (`rtl_core.file`, or the default `<name>_core.sv`) is passed to
Slang explicitly if present, so the file can have an unrelated basename.
Alternatively, an optional `RUN/.flexsoc/rtl/<itf>/inputs.f` lists ordered
run-relative `.sv`/`.v` sources and `+incdir+` directories (one entry per line).
This is a technical source seed, not the final filelist; it is not stored beside
the authored or generated RTL. Slang resolves the closure, including
additional required library sources. No project-kind branch is necessary. The JSON manifest tracks
ordered source/include SHA-256 hashes and the Slang version. The separate
Evidence record is stored under
`RUN/.flexsoc/evidence/design/rtl/flist/<itf>/`.

`--summary`, `--show` and `--validate` are read-only and never invoke Slang.
`--validate` checks the **existing** output; it does not accept authored RTL
or repair a stale filelist.

## Reading the result

- `MISSING`: no persisted closure exists.
- `CLEAN`: filelist hash, actual input hashes, source seed and Evidence match.
- `STALE`: source, vendor dependency, source seed or Config has changed since generation; new explicitly selected
  compilation units also invalidate an unseeded closure.
- `CORRUPT`: filelist or Evidence is inconsistent with its recorded integrity.

`CLEAN/VERIFIED` proves the captured dependency snapshot is consistent; it is
**not** a lint, protocol, CDC, timing or functional qualification result.

A Slang failure prevents publishing a new successful Evidence record. Fix the
reported tool error and rerun the specific interface; do not alter the other
variant results. The external library installation and Slang executable must
match your WSL toolchain.

The actual settings and source inputs are recorded directly. Qualification is
responsible for checking whether a top producer and its acceptance are required;
Filelist does not require that stage.

## Source closure as a domain object


`Filelist` owns recorded closure inspection, source identity and temporary
relocation of the native filelist. It does not generate a source closure or
execute Slang. FilelistTask owns explicit generation and publication. Consumers
use the verified closure directly rather than constructing a FilelistTask.
