# 📦 Vendor — explicit dependency acquisition

Inspect `fx vendor -h` and the selected vendor manifest/lock before fetching.
`fx vendor --fetch NAME` requests a real import; it must never be invoked as a
hidden prerequisite of another stage. Use an explicitly authorized destination
and pinned source. Missing manifests, unsafe names and existing destinations are
rejected; never invent native output or download silently. Offline-safe tests
verify rejection; a successful network fetch requires an authorized environment.
See `tests/unit/core/toolchain/` and the [execution contract](../architecture/execution.md).
