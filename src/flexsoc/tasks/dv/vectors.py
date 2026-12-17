"""Framework reader and transfer of sealed Model Test vectors."""
from __future__ import annotations

import shutil
from pathlib import Path

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.templates.dv.rtl.functional.support.export import (
    VerifiedVectors as VerifiedVectors,
    validate_vectors as validate_vectors,
    wire_records as wire_records,
    write_vectors as write_vectors,
    _identity,
)


def load_verified_vectors(run_dir: Path, case: str, seed: int, *,
                          runner: str = "python") -> VerifiedVectors:
    """Read an explicitly exported PASS vector and its sealed input closure.

    Consumers must fingerprint the returned dependencies along with their own
    execution inputs. No Model Test is invoked or implicitly accepted here.
    """
    filename = _identity(case, seed)
    if runner not in {"python", "c", "octave", "matlab"}:
        raise ValueError("invalid vector runner")
    store = EvidenceStore(run_dir)
    evidence = store.inspect_one("dv/model")
    if (evidence.state, evidence.freshness, evidence.integrity) != ("RECORDED", "CLEAN", "VERIFIED"):
        raise ValueError("Model Test vectors require current verified execution; run fx mtest --run")
    summary_key = "dv/model/results/summary.json"
    vector_key = f"dv/model/results/{runner}/vectors/{filename}"
    if not {summary_key, vector_key} <= evidence.outputs.keys():
        raise ValueError(f"verified Model Test vector missing: {runner}/{filename}")
    summary = store.read_json(store.checked_file(summary_key))
    cases, runners = summary.get("cases", {}), summary.get("runners", {})
    if (summary.get("schema") != 1 or summary.get("status") != "PASS"
            or not isinstance(cases, dict) or not isinstance(runners, dict)
            or type(runners.get(runner)) is not int or runners[runner] != 0
            or cases.get(f"{runner}:{case}" if len(runners) > 1 else case) != "PASS"):
        raise ValueError(f"Model Test case has not passed: {runner}:{case}")
    data = store.read_json(store.checked_file(vector_key))
    validate_vectors(data)
    if (data["case"], data["seed"]) != (case, seed):
        raise ValueError("vector identity disagrees with requested case and seed")
    # Include the producer seal, complete recorded inputs and outputs. A changed
    # reference, vector, result, or other sealed artifact invalidates the replay.
    dependencies = tuple(store.checked_file(key) for key in sorted(evidence.inputs.keys() | evidence.outputs.keys()))
    dependencies += (evidence.record, evidence.record.with_suffix(".sha256"))
    if store.inspect_one("dv/model") != evidence:
        raise ValueError("Model Test evidence changed while loading vectors")
    return VerifiedVectors(data, dependencies)


def transfer_verified_vectors(source: Path, target: Path, case: str, seed: int) -> VerifiedVectors:
    """Copy the sealed Model closure to a selected, compatible workspace.

    This is an explicit handoff, not a Model execution or a new attestation.
    Existing identical files are retained; conflicts are rejected before writes.
    """
    original, destination = EvidenceStore(source), EvidenceStore(target)
    if (original.run_dir.is_relative_to(destination.run_dir)
            or destination.run_dir.is_relative_to(original.run_dir)):
        raise ValueError("vector handoff requires independent workspaces")
    config = (original.workspace.metadata / "settings.json").relative_to(original.run_dir).as_posix()
    if original.workspace.metadata.name != destination.workspace.metadata.name:
        raise ValueError("vector handoff requires matching workspace metadata layout")
    config_digest = original.sha256(original.checked_file(config))
    if config_digest != destination.sha256(destination.checked_file(config)):
        raise ValueError("vector handoff requires identical workspace Config")
    vector = load_verified_vectors(original.run_dir, case, seed)
    inventory = {path.relative_to(original.run_dir).as_posix(): original.sha256(path)
                 for path in vector.dependencies}
    # Check every destination before copying anything. The Evidence seal is
    # copied last, and only the files created here are removed on failure.
    files = []
    for name, digest in inventory.items():
        path = destination.checked_file(name)
        if any(parent.exists() and not parent.is_dir() for parent in path.parents):
            raise ValueError(f"vector handoff destination conflict: {name}")
        if path.exists():
            if not path.is_file() or destination.sha256(path) != digest:
                raise ValueError(f"vector handoff destination conflict: {name}")
        else:
            files.append(name)
    created = []
    try:
        for name in files:
            src, dst = original.checked_file(name), destination.checked_file(name)
            dst.parent.mkdir(parents=True, exist_ok=True)
            with src.open("rb") as reader, dst.open("xb") as writer:
                created.append(dst)
                shutil.copyfileobj(reader, writer)
            if destination.sha256(dst) != inventory[name]:
                raise ValueError(f"vector handoff source changed: {name}")
        # Re-read both sealed closures. New or modified authored sources must
        # not become accepted just because the copied vector itself matches.
        transferred = load_verified_vectors(destination.run_dir, case, seed)
        if (original.sha256(original.checked_file(config)) != config_digest
                or destination.sha256(destination.checked_file(config)) != config_digest
                or load_verified_vectors(original.run_dir, case, seed) != vector
                or transferred.data != vector.data
                or any(original.sha256(original.checked_file(name)) != digest
                       or destination.sha256(destination.checked_file(name)) != digest
                       for name, digest in inventory.items())):
            raise ValueError("vector handoff inputs changed during transfer")
    except (OSError, ValueError):
        for path in reversed(created):
            path.unlink()
        raise
    return transferred
