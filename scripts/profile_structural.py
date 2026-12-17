#!/usr/bin/env python3
"""Measure structural Python phases on a previously generated Graph reproducer."""
import argparse
import gzip
import hashlib
import json
import platform
from pathlib import Path
import resource
import time
from zipfile import ZipFile

from flexsoc.tasks.dv.rtl.crossing.encoding import pack_document
from flexsoc.tasks.dv.rtl.crossing.structural import load_design
from flexsoc.tasks.dv.rtl.cdc import checks as cdc
from flexsoc.tasks.dv.rtl.rdc import checks as rdc


def measure(operation):
    """Return the result and wall/CPU intervals; RSS is process high-water mark."""
    wall, cpu = time.perf_counter(), time.process_time()
    result = operation()
    return result, {"wall_seconds": time.perf_counter() - wall,
                    "cpu_seconds": time.process_time() - cpu,
                    "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}


def main():
    """Read an existing reproducer without publishing or modifying Evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--itf", required=True)
    parser.add_argument("--scope", choices=("cdc", "rdc"), required=True)
    args = parser.parse_args()
    prefix = f"design/rtl/interfaces/{args.itf}/graph/"
    with ZipFile(args.archive) as archive:
        graph = json.loads(archive.read(prefix + "graph.json"))
        config = json.loads(archive.read(".fx/settings.json"))

        def read_ast():
            if prefix + "ast.json.gz" in archive.namelist():
                with archive.open(prefix + "ast.json.gz") as stream:
                    with gzip.GzipFile(fileobj=stream) as decoded:
                        return json.load(decoded)
            with archive.open(prefix + "ast.json") as stream:
                return json.load(stream)

        ast, parsing = measure(read_ast)
    design, extraction = measure(lambda: load_design(ast, graph["top"], config, consume_ast=True))
    del ast
    checks = cdc if args.scope == "cdc" else rdc
    result, analysis = measure(lambda: checks.run_checks(design, config, tuple(graph["ports"])))
    encoded, encoding = measure(lambda: json.dumps(pack_document(result), sort_keys=True,
                                                  separators=(",", ":")).encode())
    digest = hashlib.sha256()
    with args.archive.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    print(json.dumps({"scope": args.scope, "top": graph["top"],
                      "archive_sha256": digest.hexdigest(), "python": platform.python_version(),
                      "registers": len(design.registers), "crossings": result["crossing_count"],
                      "findings": sum(item["finding_count"] for item in result["checks"]),
                      "bytes": len(encoded), "sha256": hashlib.sha256(encoded).hexdigest(),
                      "phases": {"parse": parsing, "extract": extraction,
                                 "analyze": analysis, "encode": encoding}}, indent=2))


if __name__ == "__main__":
    main()
