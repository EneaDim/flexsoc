# Ethernet formal properties (not yet qualified)

`vip/` contains the interrupt mask checker; `tb/` binds it to the core.
These formal-only sources are consumed by `fx formal --run --scope ip`.
These are optional examples, not L2 prerequisites. The assertions and
companion reachability covers do not establish a proof
until the selected backend returns actual property results.
