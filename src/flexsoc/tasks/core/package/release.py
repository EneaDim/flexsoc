"""Verify logical release inventories and their physical storage representations."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import stat
import zipfile
import zlib
from collections.abc import Iterable
from contextlib import nullcontext
from pathlib import Path

from flexsoc.tasks.config.context import Workspace, METADATA_DIR
from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.design.rtl.interfaces import IP_INTERFACES

MANIFEST = f"{METADATA_DIR}/manifest.json"
PAYLOAD = f"{METADATA_DIR}/payload.zip"
HEX = re.compile(r"[0-9a-f]{64}")


def checked_root(path: Path) -> Path:
    """Reject symbolic links in any ancestor before resolving a transfer root."""
    path = path.expanduser().absolute()
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError(f"unsafe transfer path: {path}")
    return path.resolve()


def packed(name: str, metadata_dir: str = METADATA_DIR) -> bool:
    """Keep release metadata and distribution notices directly inspectable."""
    return not (name.startswith(f"{metadata_dir}/") or
                Path(name).name.lower().startswith(("license", "licence", "notice")))


def check_identity(name: object, version: object) -> None:
    """Reject unsafe library path components from authored settings."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name):
        raise ValueError("invalid IP name for library path")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("save requires a semantic version in Config")


class Release:
    """Verify an immutable release and materialize its exact logical file set."""

    def __init__(self, directory: Path):
        """Validate the manifest, physical inventory and qualification without executing tools."""
        self.directory = checked_root(directory)
        directory = self.directory
        if not directory.is_dir():
            raise ValueError("unsafe release directory")
        metadata_dir = Workspace(directory).metadata.name
        self.manifest_name = f"{metadata_dir}/manifest.json"
        self.payload_name = f"{metadata_dir}/payload.zip"
        self.metadata_dir = metadata_dir
        manifest_path = directory / self.manifest_name
        if manifest_path.is_symlink() or manifest_path.parent.is_symlink() or not manifest_path.is_file():
            raise ValueError("missing or unsafe release manifest")
        self.manifest_bytes = manifest_path.read_bytes()
        self.manifest_sha256 = hashlib.sha256(self.manifest_bytes).hexdigest()
        metadata = json.loads(self.manifest_bytes.decode("utf-8"), object_pairs_hook=EvidenceStore.unique_object)
        if not isinstance(metadata, dict):
            raise ValueError("invalid release manifest")
        self.manifest = metadata
        check_identity(metadata.get("name"), metadata.get("version"))
        level, interface = metadata.get("level"), metadata.get("interface")
        if (metadata.get("schema") not in (2, 3) or level not in ("L1", "L2", "L3", "L4") or
                interface not in (*IP_INTERFACES, "all") or not isinstance(metadata.get("files"), dict)):
            raise ValueError("invalid scoped package manifest")
        interfaces = list(IP_INTERFACES if interface == "all" else (interface,))
        folder = Path(metadata_dir) / "qualification" / level
        if interface != "all":
            folder /= interface
        workload = metadata.get("workload")
        if level in ("L3", "L4"):
            if metadata["schema"] != 3 or interface == "all" or not isinstance(workload, str) or not re.fullmatch(r"[A-Za-z_]\w*", workload):
                raise ValueError("invalid ASIC release workload scope")
            folder /= workload
        elif workload is not None:
            raise ValueError("unexpected workload in L1/L2 release")
        attestation_path = (folder / "qualification.json").as_posix()
        seal_path = (folder / "qualification.sha256").as_posix()
        if metadata.get("interfaces") != interfaces or metadata.get("attestation") != attestation_path:
            raise ValueError("package scope mismatch")
        files = metadata["files"]
        evidence = EvidenceStore(directory)
        for name, digest in files.items():
            if (name in (self.manifest_name, self.payload_name) or not isinstance(digest, str) or not HEX.fullmatch(digest)
                    or any(ord(char) < 32 or char == ":" for char in name)):
                raise ValueError("unsafe manifest path or digest")
            evidence.checked_file(name)
        for name in files:
            if any(parent.as_posix() in files or parent.as_posix() in (self.manifest_name, self.payload_name)
                   for parent in Path(name).parents):
                raise ValueError(f"conflicting manifest path: {name}")
        self.packed_files = {name for name in files if packed(name, metadata_dir)} if metadata["schema"] == 3 else set()
        regular = set(files) - self.packed_files
        expected = regular | {self.manifest_name}
        if metadata["schema"] == 3:
            storage = metadata.get("storage")
            if (not isinstance(storage, dict) or set(storage) != {"format", "archive", "sha256"}
                    or storage["format"] != "zip" or storage["archive"] != self.payload_name
                    or not isinstance(storage["sha256"], str) or not HEX.fullmatch(storage["sha256"])):
                raise ValueError("invalid package storage metadata")
            expected.add(self.payload_name)
            if EvidenceStore.sha256(directory / self.payload_name) != storage["sha256"]:
                raise ValueError("corrupt package archive")
            try:
                with zipfile.ZipFile(directory / self.payload_name) as archive:
                    entries = archive.infolist()
                    names = {entry.filename for entry in entries}
                    if len(names) != len(entries) or names != self.packed_files:
                        raise ValueError("unexpected, missing or duplicate archive entry")
                    for entry in entries:
                        mode = stat.S_IFMT(entry.external_attr >> 16)
                        if (entry.orig_filename != entry.filename or entry.is_dir() or
                                mode not in (0, stat.S_IFREG) or entry.flag_bits & 1 or
                                entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                            raise ValueError(f"unsafe archive entry: {entry.filename}")
                        with archive.open(entry) as stream:
                            digest = hashlib.sha256()
                            for block in iter(lambda: stream.read(1024 * 1024), b""):
                                digest.update(block)
                        if digest.hexdigest() != files[entry.filename]:
                            raise ValueError(f"corrupt package file: {entry.filename}")
            except (zipfile.BadZipFile, RuntimeError, EOFError, zlib.error, NotImplementedError) as exc:
                raise ValueError(f"invalid package archive: {exc}") from exc
        elif "storage" in metadata:
            raise ValueError("unexpected storage metadata in schema-2 release")
        for target in directory.rglob("*"):
            if target.is_symlink() or (not target.is_dir() and
                    (not target.is_file() or target.relative_to(directory).as_posix() not in expected)):
                raise ValueError(f"unlisted or unsafe package file: {target.relative_to(directory)}")
        for name in regular:
            target = evidence.checked_file(name)
            if not target.is_file() or EvidenceStore.sha256(target) != files[name]:
                raise ValueError(f"corrupt package file: {name}")
        if not {attestation_path, seal_path, f"{metadata_dir}/settings.json"} <= set(files):
            raise ValueError("missing package metadata files")
        attestation = EvidenceStore.read_json(directory / attestation_path)
        if (attestation.get("schema"), attestation.get("level"), attestation.get("interface"), attestation.get("interfaces"), attestation.get("status")) != (2, level, interface, interfaces, "QUALIFIED"):
            raise ValueError("package qualification scope or status mismatch")
        if attestation.get("workload") != workload:
            raise ValueError("package qualification workload mismatch")
        if attestation.get("files") != {path: digest for path, digest in files.items()
                                        if path not in (attestation_path, seal_path)}:
            raise ValueError("package qualification does not match manifest")
        if attestation.get("external_files") != metadata.get("external_files") or not isinstance(metadata.get("external_files"), dict):
            raise ValueError("external dependency inventory mismatch")
        if (directory / seal_path).read_text(encoding="ascii").strip() != EvidenceStore.sha256(directory / attestation_path):
            raise ValueError("invalid qualification seal in package")
        if level == "L2":
            l1_folder = Path(metadata_dir) / "qualification/L1"
            if interface != "all":
                l1_folder /= interface
            l1_path = (l1_folder / "qualification.json").as_posix()
            l1_seal = (l1_folder / "qualification.sha256").as_posix()
            if not {l1_path, l1_seal} <= set(files):
                raise ValueError("L2 package lacks its scoped L1 attestation")
            l1 = EvidenceStore.read_json(directory / l1_path)
            if (l1.get("schema"), l1.get("level"), l1.get("interface"), l1.get("interfaces"), l1.get("status")) != (2, "L1", interface, interfaces, "QUALIFIED"):
                raise ValueError("L2 package L1 scope mismatch")
            if (directory / l1_seal).read_text(encoding="ascii").strip() != EvidenceStore.sha256(directory / l1_path) or not isinstance(l1.get("files"), dict) or any(files.get(name) != sha for name, sha in l1["files"].items()):
                raise ValueError("invalid L1 attestation in L2 package")
        for name, digest in metadata["external_files"].items():
            if not isinstance(name, str) or not Path(name).is_absolute() or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("invalid external dependency fingerprint")
        settings = EvidenceStore.read_json(directory / f"{metadata_dir}/settings.json")
        if (settings.get("name"), settings.get("version")) != (metadata["name"], metadata["version"]):
            raise ValueError("package identity mismatch")

    def materialize(self, destination: Path, names: Iterable[str] | None = None) -> None:
        """Restore all or an explicit subset, checking each written file against its logical digest."""
        files = self.manifest["files"]
        selected = set(files) if names is None else set(names)
        if not selected <= files.keys():
            raise ValueError("requested artifact is not in the release inventory")
        destination = checked_root(destination)
        if destination == self.directory or destination.is_relative_to(self.directory):
            raise ValueError("cannot materialize inside a release")
        evidence = EvidenceStore(destination)
        original = EvidenceStore(self.directory)
        try:
            storage = (zipfile.ZipFile(original.checked_file(self.payload_name)) if selected & self.packed_files
                       else nullcontext())
            with storage as archive:
                for name in sorted(selected):
                    target = evidence.checked_file(name)
                    if target.exists():
                        if not target.is_file() or EvidenceStore.sha256(target) != files[name]:
                            raise ValueError(f"materialization conflict: {name}")
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if name in self.packed_files:
                        with archive.open(name) as stream, target.open("xb") as output:
                            shutil.copyfileobj(stream, output, length=1024 * 1024)
                    else:
                        source = original.checked_file(name)
                        shutil.copyfile(source, target)
                    if EvidenceStore.sha256(target) != files[name]:
                        raise ValueError(f"corrupt package file: {name}")
        except (zipfile.BadZipFile, RuntimeError, EOFError, zlib.error, NotImplementedError, KeyError) as exc:
            raise ValueError(f"invalid package archive: {exc}") from exc


def write_compact(source: Path, staging: Path, metadata: dict) -> Release:
    """Publish the logical inventory to staging using one verified ZIP payload."""
    source = checked_root(source)
    evidence = EvidenceStore(source)
    files = metadata["files"]
    metadata_dir = Workspace(source).metadata.name
    manifest_name = f"{metadata_dir}/manifest.json"
    payload_name = f"{metadata_dir}/payload.zip"
    # Validate all names before creating any paths in staging.
    for name in files:
        if (name in (manifest_name, payload_name) or any(ord(char) < 32 or char == ":" for char in name)
                or any(parent.as_posix() in (manifest_name, payload_name) for parent in Path(name).parents)):
            raise ValueError("unsafe manifest path")
        evidence.checked_file(name)
    (staging / metadata_dir).mkdir()
    with zipfile.ZipFile(staging / payload_name, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as archive:
        for name in sorted(files):
            path = evidence.checked_file(name)
            if not path.is_file():
                raise ValueError(f"missing or unsafe release artifact: {name}")
            if packed(name, metadata_dir):
                # Neither source timestamps nor mode bits are qualification inputs.
                entry = zipfile.ZipInfo(name)
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.create_system = 3
                entry.external_attr = (stat.S_IFREG | 0o644) << 16
                with path.open("rb") as stream, archive.open(entry, "w", force_zip64=True) as output:
                    shutil.copyfileobj(stream, output, length=1024 * 1024)
            else:
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
    manifest = {**metadata, "schema": 3, "storage": {"format": "zip", "archive": payload_name,
                "sha256": EvidenceStore.sha256(staging / payload_name)}}
    (staging / manifest_name).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # Verify the staged bytes against every qualified digest, not only the archive checksum.
    return Release(staging)
