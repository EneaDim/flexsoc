# 📦 Package — qualified compact releases

Package transfers an existing L1- or L2-qualified run. It neither executes
producers nor requalifies the design. New releases use one standard-library
ZIP/Deflate payload; no package manager or external archive tool is required.

```bash
# The current run must already be qualified.
fx package --save --library ./hw/ips

# Restore every qualified artifact into a fresh development workspace.
fx package --load ./hw/ips/demo/1.0.0 --ws ./workspace/runs/demo_imported
export FLEXSOC_WS="$PWD/workspace/runs/demo_imported"
```

A schema-3 release has one logical inventory and two physical storage areas:

```text
hw/ips/demo/1.0.0/
  .flexsoc/settings.json
  .flexsoc/manifest.json
  .flexsoc/evidence/...
  .flexsoc/trace/...
  .flexsoc/qualification/...
  .flexsoc/payload.zip
```

All qualified files outside `.flexsoc/` are stored in the payload, except
license/notice files, which remain directly accessible at their logical paths.
This includes Specification, Model, RTL, generated CSR, Filelist, Graph/AST,
functional tests, lint, crossing analysis, coverage and native proof results.
The ZIP member names are the original canonical run-relative paths. The
manifest records the SHA-256 of every logical file, plus the storage format,
archive path and archive SHA-256. There is no second inventory inside the ZIP.
Archive ordering, timestamps and mode bits are independent of workspace mtime;
qualification continues to identify the original logical bytes.

Package Save checks the current qualification snapshot, creates the compact
representation in an isolated sibling, verifies every logical digest and
publishes it only after successful verification. An existing release is
preserved by default; `--force` replaces only a verified release of identical
identity and scope. Load checks all manifest members, rejects corrupt archives,
unsafe/duplicate paths, symlinks, missing or unlisted artifacts, and verifies
restored file digests. It inspects current qualification in staging before
publishing a new workspace without changing shell context. A loaded workspace
contains regular files at their original paths, not `payload.zip`; the original
manifest is retained as release provenance, not as a workspace storage contract.

The `Release` component owns manifest verification and materialization.
`PackageTask` owns Save, Load and Compact; SoC Import uses the same component
without invoking another Task. SoC verifies the entire archived inventory in
bounded blocks and restores only the selected source closure, Graph/AST,
model, CSR/driver and provenance files needed for integration. It never writes
unselected verification outputs or modifies the source release. External
repository dependencies still require exact recorded fingerprints.

## Explicit historical conversion

Schema-2 releases remain readable. Convert them to schema 3 in a **distinct**
library without changing the original qualification, scope or logical hashes:

```bash
COMPACT="$PWD/workspace/compact_library"
for ip in ethernet gpio rv_timer uart; do
    fx package --compact "hw/ips/$ip/1.0.0" --library "$COMPACT"
done

# The compact library works directly with both consumers.
fx package --load "$COMPACT/uart/1.0.0" --ws ./workspace/runs/uart_restored
# From an accepted SoC workspace with authored composition:
fx soc --import --library "$COMPACT"
```

Compact accepts only a schema-2 source and an explicit destination library;
it never inherits workspace scope or replaces an existing release. `COMPACTED`
reports storage conversion, not new qualification (`HISTORICAL`). Verify the
converted library before explicitly replacing any checked-in release directory.
Do not compact unmanifested libraries, primitives or vendor sources. A
manifested release retains the external fingerprints but does not embed an
EDA installation. Historical release records are not rewritten.

The restored run may be edited, but its original qualification stops applying
when qualified files change. `fx qualify --show` reports `STALE` with the
reason; inspection never modifies the attestation or implicitly requalifies.

## Scoped releases

```bash
fx qualify --run --level L1 --itf axi_lite
fx package --save --level L1 --itf axi_lite --library ./workspace/l1_library
fx qualify --run --level L2 --itf axi_lite
fx package --save --level L2 --itf axi_lite
fx package --load ./hw/ips/demo/1.0.0 --ws ./workspace/runs/imported
```

Every release uses `hw/ips/<name>/<version>`, regardless of scope. The default
save scope remains L1/all. Keep intermediate L1 packages in a separate library
when publishing L2 under the same version. Existing releases are never
implicitly replaced; even `--force` requires identical level and interface
scope and a verified existing package.
Both manifest schemas record the level, selected interfaces, attestation
path, exact local file digests and external dependency fingerprints. Load
infers the scope from the manifest; explicitly supplied level/interface must
match. L2 includes the corresponding L1 attestation, common RTL and selected
interface results, review records, required CSR formal Evidence and coverage.
Optional authored IP proof results are outside the L2 release snapshot (the
accepted formal sources themselves remain included). Independent
unselected interface results are excluded. External vendor sources, tools and
policy files are fingerprinted, not bundled; this is not a self-contained
EDA installation. Load verifies the archived bytes and the staged copy, then checks the current
attestation before publishing the workspace without running tools or writing Evidence. `QUALIFIED` requires all
current gates; `HISTORICAL` means the archive is valid but current qualification
has not been established. A changed workspace path alone is not a technical
failure. The sealed source closure identifies the original workspace and
repository; consumers resolve these against the selected roots and verify SHA-256.
Historical logs and native results remain unchanged.

For an unchanged hardware design, refreshing the generated C view is independent:

```bash
fx package --load ./hw/ips/uart/1.0.0 --ws ./workspace/runs/uart_sw
fx csr --sw --force
fx evidence --summary
fx qualify --run --level L2 --itf all
fx package --save --level L2 --itf all --library ./workspace/ip_library
```

Qualification still requires actual current tool identities, intact proof results,
unchanged technical inputs and all review/trace/coverage gates. A changed Formal
producer requires an exact reconstruction of its sealed native proof plan; a
changed job, missing tool or incomplete dependency must not pass. This does not
rerun SBY. An old attestation may need a new explicit qualification because its
inventory or producer identity changed. Do not waive failed gates. A new RTL
simulation requires a current TB scaffold; regenerate and validate the TB only
when needed to replace a Makefile that embeds old execution paths.

For a new development cycle after loading, edit the imported run, accept the
changed Model inputs, rerun Model Tests and Trace, and qualify again before
saving a new release. An old qualification is not valid after editing.

## Functional save / load / edit / requalification walkthrough

Run from the repository root with a fresh destination and Python/pytest available.
Export the source run in the calling shell, and switch explicitly to the restored run after Package Load. The load destination is independent of remembered publication scope. The example assumes complete authored specifications, model and test scenarios; edit and validate those inputs before qualification.

```bash
export FLEXSOC_WS="$PWD/workspace/runs/package_demo"
fx config --init --name demo --version 1.0.0
fx config --validate
fx spec --setup
# Author CDS, TDS, requirements and testplan before accepting them.
fx spec --validate
fx model --setup --lang python
# Author the reference model.
fx model --validate
fx mtest --setup
# Author scenarios that verify the testplan.
fx mtest --validate
fx mtest --run
fx trace --run
fx qualify --level L1 --run
fx qualify --show
fx package --save --library ./workspace/ip_library

fx package --load ./workspace/ip_library/demo/1.0.0 \
  --ws ./workspace/runs/package_demo_loaded
export FLEXSOC_WS="$PWD/workspace/runs/package_demo_loaded"
fx config --summary
fx model --summary
fx mtest --show
fx qualify --show

printf '\n# Edited after load.\n' >> ./workspace/runs/package_demo_loaded/design/model/demo_model.py
fx model --summary
# The previous qualification is now displayed as STALE; do not save it.
fx qualify --show
fx model --validate
fx mtest --validate
fx mtest --run
fx trace --run
fx qualify --level L1 --run
fx qualify --show
fx package --save --library ./workspace/ip_library_updated
```

The qualified Spec inventory includes customer files and technical attachments
regardless of their format. They are restored byte-for-byte on Load.

The original library release remains unchanged. Requalifying the loaded run
produces a new attestation for the edited model. The second library path avoids
silently replacing an existing release with the same name and version; for
production release management, choose an appropriate new version instead.

See the [Package agent profile](../../../agents/core/package/profile.md).

Package composes with the read-only `Qualification` attestation verifier and
`Release` storage component. It does not construct QualifyTask or evaluate a
new qualification on behalf of the caller. Save requires the current scoped
attestation; Load continues to distinguish historical integrity from current
qualification.
