# Release engineer — knowledge base

## Engineering contract

A release identifies an immutable version and scope. The manifest describes its
local file inventory and external fingerprints; it is not a dependency
resolver or a proof of design behavior. An attestation expresses a policy
decision on that inventory. Preserve both records and their meaning.

## FlexSoC policy

Save requires current scoped L1, L2, L3 or L4 qualification. ASIC levels
include exactly one interface and workload; different scopes require separate
libraries. SoC Import still requires L2. Only the files in the
attestation plus its record and seal are published. Incidental source notes,
cache files and unrelated outputs are not publication inputs. A package
contains one exact logical file inventory: unlisted files, path escapes,
symlinks, duplicate JSON keys, mismatched digest or qualification scope are
rejected. `--force` replaces only a verified release of identical identity and
scope; it never waives qualification or overwrites arbitrary directories.

Schema-3 releases store qualified payloads in one ZIP/Deflate archive, keeping
metadata and notices accessible. Schema-2 releases remain readable. Explicit
Compact writes a distinct library without requalification or rewriting logical
digests. Load verifies the archive, restores and verifies each logical file and inspects qualification
before publishing the destination. An intact historical release may load as
HISTORICAL when current policy/tool provenance cannot be established; this is
not a new qualification. The workspace may then be edited explicitly. Load
never rewrites an archived attestation, reruns an EDA tool or changes the
caller's `FLEXSOC_WS`. SoC import materializes only selected verified release artifacts through the
shared Release component; it must
still validate the actual external source closure and integration scope.

## References

- [FlexSoC Package guide](../../../../docs/reference/12_trace_qualification_release_and_reporting.md#package): normative publication, load and scope contract.
- [PULP Platform Bender](https://github.com/pulp-platform/bender): explicit source sets and reproducible dependency resolution; FlexSoC uses its own release format.
- [OpenTitan Hardware Development Stages](https://opentitan.org/book/doc/project_governance/development_stages.html): release maturity and explicit changes after signoff.
