# 🔧 RTL Interface Tops — RTL-3

RTL-3 publishes **one externally visible top per selected CSR bus interface**.
The functional SystemVerilog remains authored once, below `design/rtl/core/`.
The register map remains authored once as HJSON, below `design/rtl/csr/`.
Generated register RTL is shared among the interface variants.

## Public workflow

```bash
fx csr --setup
# Complete authored HJSON before accepting it.
fx csr --validate
fx csr --rtl                                # runs the vendored RegGen
fx rtl --setup
# Edit the configured entry (default <ip>_core.sv) and other core modules.
fx rtl --validate
fx rtl --top --itf reg_iface
fx rtl --top --itf tlul
fx rtl --top --itf axi_lite
fx rtl --show
fx evidence --show
```

`--itf` defaults to `reg_iface` for `--top`. `--top --force` explicitly replaces
only files owned by the selected generated interface. It never replaces the
functional core or HJSON. Repeat `--top` without `--force` refuses existing
output files. `--summary`, `--show`, and their JSON equivalents never generate
or rewrite source files or Evidence records.

## Workspace

```text
RUN/design/rtl/
├── csr/
│   ├── *.hjson                    # authored banks
│   └── rtl/                       # RegGen register packages and cores
├── core/
│   ├── <ip>_core.sv               # authored integration core
│   └── *.sv                       # optional authored functional submodules
└── interfaces/
    ├── reg_iface/
    │   ├── <ip>.sv                # generated public top
    │   └── csr/*_reg_top.sv       # generated CSR frontend
    ├── tlul/
    │   ├── <ip>.sv
    │   └── csr/*_reg_top.sv
    └── axi_lite/
        ├── <ip>.sv
        └── csr/
            ├── *_reg_top.sv
            └── *_axi_lite_pkg.sv
```

Each variant exposes the same public SystemVerilog module name `<ip>`.
**Compile exactly one variant per elaboration**: including two variants at
once would create duplicate module definitions. The generated variants refer
to the same selected core module and CSR register packages; they do not copy them.

### Independent core selection

The public top name comes from Config `name`. The authored entry can use an
unrelated filename and module name. For example, with `name = widget`:

```bash
fx config --core-file blocks/entry.sv --core-module processing_engine
fx config --validate
fx rtl --validate
fx rtl --top --itf reg_iface
fx flist --run --itf reg_iface
fx graph --run --itf reg_iface
```

The generated file remains `interfaces/reg_iface/widget.sv`, declares
`module widget` and instantiates `processing_engine` as `u_core`. With
`rtl_core` absent the default remains `widget_core.sv` / `widget_core`.
The selection is checked against the authored file, Slang elaborates the
named module, and Filelist receives the selected file explicitly rather
than relying on module-name-based library lookup. Additional dependencies
continue to be resolved by Slang. All three interface variants use the
same selection; changing it invalidates their existing producer Evidence.
Regenerate the required variant explicitly (`--force` for existing outputs).

## Required inputs and contract

Top generation requires an elaborable authored core, and, when banks are present,
a **RECORDED/CLEAN/VERIFIED** CSR RTL generation. Prior authored acceptance,
Spec and Model are not prerequisites. Acceptance remains explicit for
qualification. Slang provides the AST for module identity/directions and CST
for authored parameter declarations and symbolic ANSI port widths. A selected
declaration must be present in the selected file. Parameterized non-ANSI and
explicit/interface port declarations are diagnosed rather than silently
freezing widths. This boundary contract uses the pinned Slang release.

Top and Filelist share library and ordered source-seed discovery. The optional
`.flexsoc/rtl/<interface>/inputs.f` lists run-relative compilation units and
`+incdir+` paths; the top additionally includes its selected core and required
CSR packages. Without a seed, `.sv` and `.v` are compilation units, while
headers and data remain authored Evidence inputs. Filelist owns the definitive
resolved closure, including external dependencies.

Config `csr_banks` maps each logical register bank to its authored HJSON block, clock/reset domain, Core `reg2hw`/`hw2reg` ports and external bus prefix. Bank names and clock domains are independent. Shared resets and active-high reset conversion at the CSR boundary are supported. An empty bank mapping selects a Core without CSR; omit CSR generation in that case. The `--itf` label still selects an output variant. Top generation forwards authored parameters; symbolic port declarations and resolved directions are obtained through Slang. It does not insert CDC/RDC logic or establish signoff.

## Three independent producer records

```text
RUN/.flexsoc/evidence/design/rtl/interfaces/
├── reg_iface/{evidence.json,evidence.sha256}
├── tlul/{evidence.json,evidence.sha256}
└── axi_lite/{evidence.json,evidence.sha256}
```

Each record fingerprints Config, all visible authored core files, HJSON, generated CSR
register packages, and the generated top/frontend outputs. Adding an authored
core module after acceptance makes the core **STALE**, and all existing top
variants also become **STALE**; accepting the updated core does not regenerate
any interface. Rerunning one variant only updates that variant's Evidence.
The Evidence seal state `VERIFIED` does not imply that the generated hierarchy
is electrically correct or passed synthesis, lint, CDC or simulation.

## Tool boundaries and reporting

The current environment must contain `slang` and the selected RegGen outputs.
The generator is intentionally strict: an AST extraction failure stops
publication without fabricating a successful result. `fx rtl --show` reads the
three producer states without rebuilding a top. The authoritative
compile/elaboration closure for each interface, its external library
requirements and full filelists belong to RTL-4.

TL-UL uses the vendored OpenTitan adapter and AXI-Lite uses the vendored PULP
`axi_lite_to_reg` frontend and AXI-Lite type macros. The external protocol
sources, packages and include directories must be resolved by the per-variant
filelist; neither frontend is qualified merely by generating its wrapper.

DV RTL lint, CDC/RDC, formal, functional testbenches and L2 Qualification remain
out of scope. L1 Package behavior is unchanged: a release can hold multiple
interfaces without declaring any of them L2-qualified.

The generated top groups clock/reset ports, functional ports, and CSR bus
ports using the Slang-elaborated core port contract. The Jinja2 template
formats CSR interfaces, CSR instances, and the core instance separately;
formatting does not change connectivity or bus-front-end ownership.
