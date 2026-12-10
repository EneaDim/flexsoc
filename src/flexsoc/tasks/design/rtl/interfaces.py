"""Supported RTL transports and the independent IP qualification scope."""

IP_INTERFACES = ("reg_iface", "tlul", "axi_lite")
RTL_INTERFACES = (*IP_INTERFACES, "axi")
