"""Record and inspect run-local SHA-256 evidence without invoking producers."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.evidence.sources import authored_inventory


def evidence_state(freshness: str, integrity: str, *, present: bool = True) -> str:
    """Summarize the existing Evidence dimensions without persisting another state."""
    if integrity in {"CORRUPT", "INVALID"}:
        return "INVALID"
    if not present or integrity == "MISSING":
        return "MISSING"
    if freshness == "STALE":
        return "STALE"
    if integrity != "VERIFIED" or freshness != "CLEAN":
        return "INVALID"
    return "CLEAN"


@dataclass(frozen=True, slots=True)
class EvidenceEntry:
    """Describe one stage record and its observed freshness and integrity."""

    stage: str
    state: str
    freshness: str
    integrity: str
    record: Path
    inputs: dict[str, str] = field(default_factory=dict)
    outputs: dict[str, str] = field(default_factory=dict)
    changes: dict[str, str | None] = field(default_factory=dict)
    reason: str = ""


class EvidenceStore:
    """Own the run-local evidence format, hashing and publication."""

    def __init__(self, run_dir: Path):
        """Locate the evidence root without creating files."""
        self.workspace = Workspace(run_dir)
        self.run_dir = self.workspace.root
        self.directory = self.workspace.metadata / "evidence"

    def publish(self, action: str, stage: str | None, inputs: Mapping[str, Path],
                outputs: Mapping[str, Path] | None = None) -> EvidenceEntry:
        """Publish one accepted or recorded inventory and verify its sealed result."""
        outputs = {} if outputs is None else outputs
        if action == "accept":
            if outputs:
                raise ValueError("accepted evidence cannot have outputs")
            state = "ACCEPTED"
        elif action == "record":
            state = "RECORDED"
        else:
            raise ValueError(f"unknown evidence action: {action}")

        # Both write actions share one publication path; only the stage decides
        # which files to record and whether they were accepted or produced.
        path = self.stage_path(stage)
        seal = path.with_suffix(".sha256")
        if not inputs and not outputs:
            raise ValueError("cannot record evidence without files")
        if inputs.keys() & outputs.keys():
            raise ValueError("evidence input/output overlap")
        payload = {"state": state, "inputs": self.fingerprint(inputs),
                   "outputs": self.fingerprint(outputs)}
        self.checked_file(path.relative_to(self.run_dir).as_posix())
        self.checked_file(seal.relative_to(self.run_dir).as_posix())
        if any(p.exists() and not p.is_file() for p in (path, seal)):
            raise ValueError(f"unsafe evidence destination: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        content = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode()
        self.write(path, content)
        self.write(seal, (hashlib.sha256(content).hexdigest() + "\n").encode())
        return self.inspect_one(stage)

    def revalidate_record(self, stage: str) -> EvidenceEntry:
        """Renew a verified production seal without accepting changed results.

        Domain readers must first validate their live upstream dependencies.
        Preserve the exact recorded bytes: computing replacement hashes for
        edited generated artifacts would falsely certify unexecuted analysis.
        """
        entry = self.inspect_one(stage)
        if (entry.state, entry.freshness, entry.integrity) != ("RECORDED", "CLEAN", "VERIFIED"):
            raise ValueError(f"{stage}: recorded Evidence is not current; rerun the producer")
        path = self.stage_path(stage)
        seal = path.with_suffix(".sha256")
        content = path.read_bytes()
        expected = {"state": entry.state, "inputs": entry.inputs, "outputs": entry.outputs}
        digest = hashlib.sha256(content).hexdigest()
        if (json.loads(content, object_pairs_hook=self.unique_object) != expected
                or seal.read_text(encoding="ascii").strip() != digest):
            raise ValueError(f"{stage}: Evidence changed during validation")
        self.write(path, content)
        self.write(seal, (digest + "\n").encode())
        refreshed = self.inspect_one(stage)
        if (refreshed.freshness, refreshed.integrity) != ("CLEAN", "VERIFIED"):
            raise ValueError(f"{stage}: files changed during validation")
        return refreshed

    def inspect(self) -> tuple[EvidenceEntry, ...]:
        """Inspect discovered records and seals without creating or changing files."""
        if self.directory.is_symlink() or self.workspace.metadata.is_symlink():
            raise ValueError(f"unsafe evidence directory: {self.directory}")
        names: set[str] = set()
        if self.directory.exists():
            for path in self.directory.rglob("evidence.json"):
                names.add(path.parent.relative_to(self.directory).as_posix())
            for path in self.directory.rglob("evidence.sha256"):
                names.add(path.parent.relative_to(self.directory).as_posix())
        entries = []
        for name in sorted(names):
            try:
                entries.append(self.inspect_one(name))
            except ValueError as exc:
                # A malformed discovered stage must not hide valid neighbors.
                entries.append(EvidenceEntry(name, "UNKNOWN", "UNKNOWN", "CORRUPT",
                                             self.directory / name / "evidence.json", reason=str(exc)))
        return tuple(entries)

    def stage_path(self, stage: str | None) -> Path:
        """Validate the public stage identifier before constructing a record path."""
        if not stage or any(not part or not part.replace("_", "").replace("-", "").isalnum()
                            for part in stage.split("/")):
            raise ValueError("invalid evidence stage path")
        return self.directory / stage / "evidence.json"

    def inspect_one(self, stage: str) -> EvidenceEntry:
        """Verify a stage record and compare its hashes against current files."""
        path = self.stage_path(stage)
        seal = path.with_suffix(".sha256")
        try:
            self.checked_file(path.relative_to(self.run_dir).as_posix())
            self.checked_file(seal.relative_to(self.run_dir).as_posix())
            if not path.exists() and not seal.exists():
                return EvidenceEntry(stage, "MISSING", "UNKNOWN", "MISSING", path)
            if not path.is_file() or not seal.is_file():
                raise ValueError(f"missing or unsafe evidence record or seal: {path}")
            content = path.read_bytes()
            if seal.read_text(encoding="ascii").strip() != hashlib.sha256(content).hexdigest():
                raise ValueError("evidence seal mismatch")
            data = json.loads(content, object_pairs_hook=self.unique_object)
            if (not isinstance(data, dict) or data.get("state") not in {"ACCEPTED", "RECORDED"}
                    or not isinstance(data.get("inputs"), dict)
                    or not isinstance(data.get("outputs"), dict)):
                raise ValueError("invalid evidence record")
            if not data["inputs"] and not data["outputs"]:
                raise ValueError("empty evidence inventory")
            if data["inputs"].keys() & data["outputs"].keys():
                raise ValueError("evidence input/output overlap")
            if data["state"] == "ACCEPTED" and data["outputs"]:
                raise ValueError("accepted evidence cannot have outputs")
            changes: dict[str, str | None] = {}
            for name, digest in {**data["inputs"], **data["outputs"]}.items():
                if (not isinstance(digest, str) or len(digest) != 64
                        or any(c not in "0123456789abcdef" for c in digest)):
                    raise ValueError(f"invalid evidence SHA-256: {name}")
                target = self.checked_file(name)
                current = self.sha256(target) if target.is_file() else None
                if current != digest:
                    changes[name] = current
            # Existing hashes cannot detect newly added authored sources.
            inventory = authored_inventory(self.run_dir, stage, data["state"])
            # A portable replay records the full Model Test input/output closure.
            # Detect newly added Model sources as well as changed recorded bytes,
            # without imposing a Model prerequisite on unrelated RTL tests.
            model_record = (self.directory / "dv/model/evidence.json").relative_to(self.run_dir).as_posix()
            if (stage != "dv/model" and model_record in data["inputs"]
                    and any(name.startswith("dv/model/results/") and "/vectors/" in name
                            for name in data["inputs"])):
                inventory += authored_inventory(self.run_dir, "dv/model", "RECORDED")
            for source in inventory:
                name = source.relative_to(self.run_dir).as_posix()
                if name not in data["inputs"] and name not in data["outputs"]:
                    changes[name] = None
            return EvidenceEntry(stage, data["state"], "STALE" if changes else "CLEAN",
                                 "VERIFIED", path, data["inputs"], data["outputs"], changes)
        except (OSError, ValueError, TypeError, UnicodeError, KeyError) as exc:
            return EvidenceEntry(stage, "UNKNOWN", "UNKNOWN", "CORRUPT", path, reason=str(exc))

    @staticmethod
    def unique_object(pairs: list[tuple]) -> dict:
        """Decode an object without silently discarding duplicate JSON keys."""
        result = {}
        for name, value in pairs:
            if name in result:
                raise ValueError(f"duplicate JSON key: {name}")
            result[name] = value
        return result

    @staticmethod
    def read_json(path: Path) -> dict:
        """Read a regular JSON object without duplicate keys or symlink traversal."""
        if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
            raise ValueError(f"missing or unsafe JSON file: {path}")
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=EvidenceStore.unique_object)
        if not isinstance(data, dict):
            raise ValueError(f"invalid JSON object: {path}")
        return data

    def checked_file(self, name: str) -> Path:
        """Resolve one canonical run-relative name without traversing symlinks."""
        if (not isinstance(name, str) or not name or "\\" in name
                or Path(name).is_absolute() or ".." in Path(name).parts
                or name == "." or Path(name).as_posix() != name):
            raise ValueError(f"unsafe evidence file: {name}")
        target = self.run_dir / name
        if any(path.is_symlink() for path in (target, *target.parents)
               if path.is_relative_to(self.run_dir)):
            raise ValueError(f"unsafe recorded file: {name}")
        return target

    def fingerprint(self, sources: Mapping[str, Path]) -> dict[str, str]:
        """Collect SHA-256 values for explicitly named files inside this run."""
        hashes: dict[str, str] = {}
        for name, source in sources.items():
            path = self.checked_file(name)
            if path != Path(source):
                raise ValueError(f"unsafe evidence file: {name}")
            hashes[name] = self.sha256(path)
        return hashes

    @staticmethod
    def sha256(path: Path) -> str:
        """Hash one regular file without following a final-component symlink."""
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"missing or unsafe file: {path}")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def write(self, destination: Path, data: bytes) -> None:
        """Atomically replace one evidence record or its seal."""
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".evidence-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        try:
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
