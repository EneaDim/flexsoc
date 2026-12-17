"""Supported RTL transports and the independent IP qualification scope."""

IP_INTERFACES = ("reg_iface", "tlul", "axi_lite")
ASIC_INTERFACES = (*IP_INTERFACES, "direct")
BUS_INTERFACES = (*IP_INTERFACES, "axi")
RTL_INTERFACES = (*BUS_INTERFACES, "direct")


def rtl_top_path(run, config, interface):
    """Resolve the authored direct entry or the existing generated bus top.

    Keep the qualification bus set independent of the exploratory direct scope.
    """
    from flexsoc.tasks.config.config import direct_target, rtl_core_selection

    if interface == "direct":
        file, _ = rtl_core_selection(config)
        if not direct_target(config):
            raise ValueError("direct requires rtl_core.module to equal the configured name")
        if any((run / "design/rtl/csr").glob("*.hjson")):
            raise ValueError("direct requires no authored CSR register map")
        return run / "design/rtl/core" / file
    if direct_target(config):
        raise ValueError("authored direct top requires --itf direct")
    return run / "design/rtl/interfaces" / interface / f"{config['name']}.sv"
