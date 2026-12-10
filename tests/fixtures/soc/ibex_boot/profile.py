"""Select a fabric for the same authored bare-metal SoC fixture."""


def select_fabric(composition: dict, xbar: dict, interface: str, buffered: bool = False) -> None:
    """Change only the fabric-specific endpoint types and pipeline options."""
    xbar["protocol"] = interface
    for instance in composition["instances"]:
        instance["interface"] = interface
        for endpoint in instance["endpoints"]:
            if endpoint["type"] == "device":
                endpoint["protocol"] = interface
    for node in xbar["nodes"]:
        node["pipeline"] = buffered
        if node["endpoint"].split(".")[0] in (*composition["memories"], *composition["roms"]):
            node["endpoint"] = node["endpoint"].split(".")[0] + "." + interface
