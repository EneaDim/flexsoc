"""Lossless native AST storage shared by Graph, crossing analysis and SoC import."""
from __future__ import annotations

import gzip
import json
import shutil
from pathlib import Path

from flexsoc.tasks.core.evidence.store import EvidenceStore

RAW_AST = "ast.json"
COMPRESSED_AST = "ast.json.gz"


def ast_name(index: dict) -> str:
    """Resolve only the two supported versioned native artifact names."""
    if index.get("schema") == 1 and index.get("ast_file", RAW_AST) == RAW_AST:
        return RAW_AST
    if index.get("schema") == 2 and index.get("ast_file") == COMPRESSED_AST:
        return COMPRESSED_AST
    raise ValueError("unsupported Graph AST storage schema")


def read_ast(path: Path) -> dict:
    """Read the exact native JSON from a regular raw or compressed artifact."""
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file():
        raise ValueError(f"missing or unsafe AST file: {path}")
    if path.name == RAW_AST:
        opener = open
    elif path.name == COMPRESSED_AST:
        opener = gzip.open
    else:
        raise ValueError(f"unsupported AST file: {path}")
    with opener(path, "rt", encoding="utf-8") as stream:
        data = json.load(stream, object_pairs_hook=EvidenceStore.unique_object)
    if not isinstance(data, dict):
        raise ValueError(f"invalid AST object: {path}")
    return data


def compress_ast(source: Path, destination: Path) -> None:
    """Compress native bytes in bounded chunks with deterministic gzip headers."""
    with source.open("rb") as raw, destination.open("xb") as output:
        with gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0, compresslevel=3) as compressed:
            shutil.copyfileobj(raw, compressed, length=1024 * 1024)
