"""Transfer qualified releases between compact libraries and development workspaces."""
from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from flexsoc.tasks.base import InternalTask
from flexsoc.tasks.config.context import Workspace, repository_root
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.core.package.release import Release, checked_root, check_identity, write_compact
from flexsoc.tasks.core.qualify.qualify import Qualification, QualifyRequest
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES


@dataclass(frozen=True)
class PackageRequest:
    """Describe one save, load or compact action without redundant identity arguments."""

    action: str
    run_dir: Path | None = None
    source: Path | None = None
    library: Path | None = None
    force: bool = False
    level: str | None = None
    interface: str | None = None
    test: str | None = None


@dataclass(frozen=True)
class PackageResult:
    """Report the published release or newly materialized development run."""

    status: str
    path: Path
    name: str
    version: str
    level: str
    interfaces: tuple[str, ...] = IP_INTERFACES
    qualification: str = "QUALIFIED"
    workload: str | None = None


class PackageTask(InternalTask[PackageResult]):
    """Publish or restore a qualified snapshot without running its producers."""

    def __init__(self, request: PackageRequest):
        """Store the explicit transfer action without filesystem side effects."""
        self.request = request

    def run(self) -> PackageResult:
        """Dispatch the requested transfer without implicit migration or qualification."""
        if self.request.action == "save":
            return self.save()
        if self.request.action in ("load", "compact"):
            if self.request.source is None:
                raise ValueError("release source is required")
            release = Release(self.request.source)
            metadata = release.manifest
            if ((self.request.level is not None and self.request.level != metadata["level"]) or
                    (self.request.interface is not None and self.request.interface != metadata["interface"]) or
                    (self.request.test is not None and self.request.test != metadata.get("workload"))):
                raise ValueError("requested release level/interface does not match manifest")
            if self.request.action == "compact":
                if (metadata["schema"] != 2 or self.request.library is None or self.request.force
                        or any(value is not None for value in (self.request.run_dir, self.request.level,
                                                               self.request.interface, self.request.test))):
                    raise ValueError("compact requires a schema-2 release and a distinct explicit library")
                return self.publish(release.directory, metadata, "COMPACTED")
            return self.load(release)
        raise ValueError(f"unsupported Package action: {self.request.action}")

    def save(self) -> PackageResult:
        """Publish only the currently qualified scope of the selected workspace."""
        run = Workspace(self.request.run_dir).root
        settings = EvidenceStore.read_json(Workspace(run).metadata / "settings.json")
        name, version = settings.get("name"), settings.get("version")
        check_identity(name, version)
        level, interface = self.request.level or "L1", self.request.interface or "all"
        if self.request.test is not None and level not in ("L3", "L4"):
            raise ValueError("workload selection requires L3 or L4")
        qualifier = Qualification(QualifyRequest("show", run, level, interface, self.request.test or "smoke"))
        if qualifier.inspect().status != "QUALIFIED":
            raise ValueError(f"run has no valid {level}/{interface} qualification")
        document = EvidenceStore.read_json(qualifier.path)
        files = dict(document["files"])
        for path in (qualifier.path, qualifier.seal):
            files[path.relative_to(run).as_posix()] = EvidenceStore.sha256(path)
        metadata = {"level": level, "name": name, "version": version, "interface": interface,
                    "interfaces": list(qualifier.interfaces), "attestation": qualifier.path.relative_to(run).as_posix(),
                    "external_files": document["external_files"], "files": files}
        if qualifier.workload is not None:
            metadata["workload"] = qualifier.workload
        return self.publish(run, metadata, "SAVED")

    def publish(self, source: Path, metadata: dict, status: str) -> PackageResult:
        """Build and verify a compact release before replacing an authorized destination."""
        name, version, level = (metadata[key] for key in ("name", "version", "level"))
        library = checked_root(self.request.library or repository_root() / "hw/ips")
        destination = checked_root(library / name / version)
        if destination == source or destination.is_relative_to(source) or source.is_relative_to(destination):
            raise ValueError("release destination overlaps its source")
        previous = None
        if destination.exists():
            if not self.request.force:
                raise FileExistsError(f"release already exists: {destination}")
            previous = Release(destination)
            if any(previous.manifest[key] != metadata[key] for key in ("name", "version", "level", "interface")):
                raise ValueError("existing release has a different identity or scope")
            if previous.manifest.get("workload") != metadata.get("workload"):
                raise ValueError("existing release has a different workload scope")
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".release-", dir=destination.parent))
        try:
            write_compact(source, staging, metadata)
            if destination.exists() or destination.is_symlink():
                if previous is None or Release(destination).manifest_sha256 != previous.manifest_sha256:
                    raise FileExistsError(f"release destination changed: {destination}")
                backup = Path(tempfile.mkdtemp(prefix=".previous-release-", dir=destination.parent))
                backup.rmdir()
                os.rename(destination, backup)
                try:
                    os.rename(staging, destination)
                except OSError:
                    os.rename(backup, destination)
                    raise
                shutil.rmtree(backup)
            else:
                os.rename(staging, destination)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        return PackageResult(status, destination, name, version, level, tuple(metadata["interfaces"]),
                             "HISTORICAL" if status == "COMPACTED" else "QUALIFIED", metadata.get("workload"))

    def load(self, release: Release) -> PackageResult:
        """Restore the complete logical inventory and inspect current qualification in staging."""
        metadata = release.manifest
        name, version = metadata["name"], metadata["version"]
        destination = checked_root(self.request.run_dir or
                                   repository_root() / "workspace/runs" / f"{name}_{version.replace('.', '_')}")
        if destination.exists() or destination.is_relative_to(release.directory):
            raise FileExistsError(f"unsafe or existing run: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".load-", dir=destination.parent))
        try:
            release.materialize(staging)
            # Preserve the physical release manifest as provenance, not as a workspace storage instruction.
            (staging / release.manifest_name).write_bytes(release.manifest_bytes)
            decision = Qualification(QualifyRequest("show", staging, metadata["level"], metadata["interface"],
                                                    metadata.get("workload", "smoke"))).inspect()
            if destination.exists() or destination.is_symlink():
                raise FileExistsError(f"run already exists: {destination}")
            os.rename(staging, destination)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        return PackageResult("LOADED", destination, name, version, metadata["level"], tuple(metadata["interfaces"]),
                             "QUALIFIED" if decision.status == "QUALIFIED" else "HISTORICAL", metadata.get("workload"))
