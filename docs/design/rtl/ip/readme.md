# 🔧 RTL IP — authored core and generated interface tops

The RTL stage is documented in its two active guides:

- [Authored RTL Core](../core/readme.md): setup, editing and source acceptance.
- [RTL Interface Tops](../interfaces/readme.md): Slang-resolved core selection,
  CSR integration and generation of each interface.
- [Filelist](../flist/readme.md) and [Graph](../graph/readme.md): subsequent
  independent elaboration operations.

`fx rtl --setup` creates the selected core scaffold; `fx rtl --validate`
accepts authored sources. `fx rtl --top --itf reg_iface` generates the
interface wrapper and public top from the named, accepted integration
module. Use `fx config --core-file PATH --core-module MODULE` to select an
entry independently of its filename and the public IP name. See the core
and interface guides for the exact commands and Evidence contract.
