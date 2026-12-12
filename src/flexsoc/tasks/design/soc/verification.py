"""Describe configured verification endpoints and track imported functional models."""
from __future__ import annotations

import json
from pathlib import Path

from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.design.soc.composition import Composition, read_hjson, safe_path
from flexsoc.tasks.design.soc.interconnect.topology import Topology


def scaffold_context(run: Path, *, required: bool = True) -> dict:
    """Return optional authored endpoint context without generating RTL or accepting inputs."""
    settings = Workspace(run).metadata / "settings.json"
    if not settings.is_file():
        return {}
    values = json.loads(safe_path(settings).read_text(encoding="utf-8"))
    if values.get("kind") != "soc":
        return {}
    folder = run / "design/soc"
    if not all((folder / name).is_file() for name in ("soc.hjson", "xbar.hjson")):
        return {}
    soc, xbar = (safe_path(folder / name) for name in ("soc.hjson", "xbar.hjson"))
    try:
        composition = Composition.parse(read_hjson(soc), values)
        topology = Topology.parse(read_hjson(xbar), composition, values)
    except (ValueError, KeyError, TypeError):
        if required:
            raise
        # Functional model authoring can precede a complete RTL architecture.
        return {}
    return verification_context(composition, topology, values)


def verification_context(composition: Composition, topology: Topology, settings: dict) -> dict:
    """Describe endpoint names and local memory sizes, not a functional fabric."""
    windows = {node.endpoint: node.ranges[0] for node in topology.nodes if node.role == "device"}
    return {
        "protocol": topology.protocol,
        "data_width": topology.data_width,
        "addr_width": topology.addr_width,
        "hosts": tuple(node.endpoint for node in topology.nodes if node.role == "host"),
        "external_hosts": composition.external_hosts,
        "lite_devices": composition.lite_devices,
        "clock": settings["clock_domains"][0]["clock"],
        "reset": settings["clock_domains"][0]["reset"],
        "windows": windows,
        "memories": {name: windows[f"{name}.{topology.protocol}"][1] for name in composition.memories},
        "peripherals": {instance.name: f"packages/{instance.ip}/{instance.version}/design/model/{instance.ip}_model.py"
                        for instance in composition.instances if instance.source_type == "package"},
    }


def model_inputs(run: Path) -> tuple[Path, ...]:
    """Track authored composition and imported model bytes independently of RTL evidence."""
    settings = Workspace(run).metadata / "settings.json"
    if not settings.is_file():
        return ()
    values = json.loads(safe_path(settings).read_text(encoding="utf-8"))
    if not isinstance(values, dict):
        raise ValueError("invalid model dependency settings")
    if values.get("kind") != "soc":
        return ()
    authored = run / "design/soc"
    paths = [settings, *(path for path in (authored / "soc.hjson", authored / "xbar.hjson")
                         if path.is_file())]
    manifest = authored / "imports.json"
    if manifest.is_file():
        document = json.loads(safe_path(manifest).read_text(encoding="utf-8"))
        if not isinstance(document, dict) or not isinstance(document.get("files"), dict):
            raise ValueError("invalid imported model inventory")
        inventory = document["files"]
        imported = []
        for name in sorted(inventory):
            parts = Path(name).parts
            if len(parts) >= 6 and parts[0] == "packages" and parts[3:5] == ("design", "model"):
                imported.append(safe_path(run / "design/rtl/dependencies" / name))
        if imported:
            paths.extend((manifest, *imported))
    return tuple(safe_path(path) for path in paths)
