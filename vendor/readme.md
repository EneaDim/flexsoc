# Vendored tools and sources

RegGen uses `opentitan_reggen.vendor.hjson` and `opentitan_reggen.lock.hjson`,
with the existing OpenTitan Git revision and FlexSoC patches. TLGen and the
bootstrap vendor importer are migrated unchanged from the supplied FlexSoC
source snapshot. Their `*.lock.json` files pin the original archive and every
vendored file by SHA-256. An upstream Git revision has not been established;
these are content-pinned snapshots, **not** verified OpenTitan revision pins.
Keep their upstream notices and the Apache-2.0 license.

`FabricGenerator` invokes `opentitan_tlgen/util/tlgen.py` with the pinned
RegGen utility directory on `PYTHONPATH`; it does not duplicate RegGen.
`VendorTask` invokes `opentitan_vendor/util/vendor.py` after verifying its
snapshot lock. No tool uses `src/util`.

`fx vendor --fetch NAME` remains the explicit import action for existing
Git-pinned `*.vendor.hjson` / `*.lock.hjson` pairs. TLGen and the bootstrap
importer are checked-in content snapshots, not fetchable Git manifests until
an upstream revision and the local delta have been reconciled. Restore their
exact tracked files from the repository if needed. Do not relabel or replace
the snapshots with an unverified upstream checkout.
