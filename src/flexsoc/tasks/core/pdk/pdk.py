"""Own explicit PDK selection, acceptance, discovery and installation actions."""
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.pdk.catalogue import CATALOGUE
from flexsoc.tasks.core.pdk.install import discover, fetch, fetch_pdk, installed, revisions
from flexsoc.tasks.core.pdk.views import Technology, accepted_technology


@dataclass(frozen=True)
class PDKRequest:
    """Select a technology operation and optional workspace or source revision."""

    action: str = "summary"
    run_dir: Path | None = None
    name: str | None = None
    revision: str | None = None
    provider: str | None = None


@dataclass(frozen=True)
class PDKResult:
    """Return technology availability or the independently checked acceptance state."""

    action: str
    status: str
    name: str | None = None
    freshness: str = "UNKNOWN"
    integrity: str = "MISSING"
    details: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        """Serialize the public result without resolving new files."""
        return asdict(self)


class PDKTask(InternalTask[PDKResult]):
    """Manage technology metadata without executing any downstream ASIC producer."""

    def __init__(self, request: PDKRequest):
        """Bind only the typed operation; discovery does not require a workspace."""
        self.request = request

    def run(self) -> PDKResult:
        """Dispatch a single action; never implicitly install or accept technology."""
        action, name = self.request.action, self.request.name
        if name is not None and name not in CATALOGUE:
            raise ValueError(f"unknown PDK: {name}")
        if self.request.revision is not None and action not in ("fetch", "views"):
            raise ValueError("--revision requires --fetch or --views")
        if self.request.provider is not None and action not in ("fetch", "views", "revisions"):
            raise ValueError("--provider requires --fetch, --views or --revisions")
        if action == "list" or (action == "show" and name):
            selected = (name,) if name else tuple(CATALOGUE)
            return PDKResult(action, "CATALOGUE", name, details={key: self.describe(key) for key in selected})
        if action in ("views", "revisions"):
            if name is None:
                raise ValueError(f"--{action} requires --name")
            provider = self.request.provider or "ciel"
            data = (discover(name, provider, self.request.revision) if action == "views" else revisions(name, provider))
            return PDKResult(action, "DISCOVERED", name, details=data)
        if action == "fetch":
            if name is None:
                raise ValueError("--fetch requires --name")
            provider = self.request.provider or "orfs"
            if provider != "orfs":
                return PDKResult(action, "FETCHED", name, details=fetch_pdk(name, provider, self.request.revision))
            root = fetch(name, self.request.revision)
            return PDKResult(action, "FETCHED", name, details={"orfs_root": str(root), "revision": self.request.revision})
        if name is not None and action != "setup":
            raise ValueError("--name applies to setup, fetch or catalogue inspection")
        root = Workspace(self.request.run_dir).root
        store = EvidenceStore(root)
        settings = store.checked_file("pdk/settings.json")
        manifest = store.checked_file("pdk/views.json")
        if action == "setup":
            if not (Workspace(root).metadata / "settings.json").is_file():
                raise ValueError("initialize workspace configuration before PDK setup")
            if settings.exists():
                existing = store.read_json(settings)
                if name is not None and existing.get("pdk") != name:
                    raise ValueError("existing PDK selection differs; edit settings.json explicitly")
                return PDKResult(action, "PRESERVED", existing.get("pdk"), details={"settings": str(settings)})
            data = Technology.defaults(name or "nangate45")
            settings.parent.mkdir(parents=True, exist_ok=True)
            store.write(settings, (json.dumps(data, indent=2) + "\n").encode())
            return PDKResult(action, "CREATED", data["pdk"], details={"settings": str(settings)})
        if action == "validate":
            before = store.sha256(settings)
            tech = Technology.read(store.read_json(settings))
            tech.validate_extra_timing_views()
            inventory = tech.inventory()
            if store.sha256(settings) != before:
                raise ValueError("PDK selection changed during validation")
            payload = (json.dumps(inventory, indent=2, sort_keys=True) + "\n").encode()
            if not manifest.exists() or manifest.read_bytes() != payload:
                store.write(manifest, payload)
            entry = store.publish("accept", "pdk", {"pdk/settings.json": settings, "pdk/views.json": manifest})
            return PDKResult(action, "ACCEPTED", tech.name, entry.freshness, entry.integrity,
                             {"settings": str(settings), "views": str(manifest), "files": len(inventory["files"]), "source_revision": inventory["source_revision"]})
        if action not in ("show", "summary"):
            raise ValueError(f"unsupported PDK action: {action}")
        entry = store.inspect_one("pdk")
        try:
            tech = accepted_technology(store)
        except (OSError, ValueError) as exc:
            return PDKResult(action, entry.state, freshness="STALE" if entry.freshness == "CLEAN" else entry.freshness,
                             integrity=entry.integrity, details={"reason": str(exc), "settings": str(settings)})
        details = {"settings": str(settings), "orfs_root": str(tech.orfs_root), "platform": tech.platform,
                   "corners": {key: str(path) for key, path in tech.corners.items()},
                   "sta_corners": {key: str(path) for key, path in tech.timing_corners.items()},
                   "cell_models": list(map(str, tech.cell_models)), "views": str(manifest),
                   "source_revision": store.read_json(manifest)["source_revision"]}
        return PDKResult(action, entry.state, tech.name, entry.freshness, entry.integrity, details)

    @staticmethod
    def describe(name: str) -> dict:
        """Inspect configured default views without modifying the installation."""
        result = {**asdict(CATALOGUE[name]), "installed_revisions": installed(name)}
        try:
            tech = Technology.read(Technology.defaults(name))
        except (OSError, ValueError) as exc:
            return {**result, "available": False, "reason": str(exc)}
        return {**result, "available": True, "orfs_root": str(tech.orfs_root)}
