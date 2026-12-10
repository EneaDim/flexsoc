"""Direct SymbiYosys integration: native obligations, status and trace provenance."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path

from flexsoc.executors.process import ExecutionContext
from flexsoc.templates.engine import templates

MACROS = re.compile(r"`(ASSERT\w*|COVER\w*|ASSUME\w*)\s*\(\s*(\w+)\s*,")
SUPPORTED = {"ASSERT", "ASSERT_NEVER", "ASSERT_I", "ASSERT_INIT", "ASSERT_IF", "ASSERT_PULSE",
             "COVER", "COVER_FPV", "ASSUME", "ASSUME_I", "ASSUME_FPV", "ASSUME_I_FPV"}
UNSUPPORTED = re.compile(r"`ASSERT_(?:KNOWN|FINAL|AT_RESET(?:_AND_FINAL)?|INIT_NET)\s*\(")
LABELS = re.compile(r"\b(\w+)\s*:\s*(assert|cover|assume)\b")


def digest(path: Path) -> str:
    """Fingerprint a source or executable exactly as consumed."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def native_label(hierarchy: str) -> str:
    """Match the obligation leaf, never an unrelated instance-name substring."""
    return str(hierarchy).rsplit(".", 1)[-1].lstrip("\\")


def inventory(text: str, *, native_only: bool = False, locations: bool = False) -> dict:
    """Read named declarations; authored FORMAL uses native named statements.

    Location queries return only unambiguous declaration lines. Inline
    RTL macros remain inventory obligations, even if a frontend disables them.
    """
    text = re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    if locations:
        found = {}
        for pattern, group in ((LABELS, 1), (MACROS, 2)):
            for match in pattern.finditer(text):
                found.setdefault(match[group], []).append(text.count("\n", 0, match.start()) + 1)
        return {name: lines[0] for name, lines in found.items() if len(lines) == 1}
    if native_only and MACROS.search(text):
        raise ValueError("authored FORMAL requires named native assert/assume/cover statements; do not use assertion macros")
    if UNSUPPORTED.search(text):
        raise ValueError("authored macro is disabled or unsupported in the Yosys implementation")
    labels = {}
    for macro, name in MACROS.findall(text):
        if macro not in SUPPORTED:
            raise ValueError(f"unsupported or disabled formal macro: {macro} ({name})")
        if name in labels:
            raise ValueError(f"duplicate authored formal property label: {name}")
        labels[name] = macro.split("_")[0]
    for name, kind in LABELS.findall(text):
        if name in labels:
            raise ValueError(f"duplicate authored formal property label: {name}")
        labels[name] = kind.upper()
    return labels


def normalized(mode: str, native: str, overall: str, reachable: bool) -> str:
    """Do not confuse bounded success or induction traces with proofs/refutations."""
    if overall in ("ERROR", "CANCELLED"):
        return "NOT_RUN"
    if mode == "cover":
        if native == "PASS" and reachable:
            return "COVERED"
    elif native == "FAIL" and reachable:
        return "FAILED"
    elif mode == "prove" and native == "PASS" and overall == "PASS":
        return "PROVEN"
    if overall == "TIMEOUT":
        return "TIMEOUT"
    return "UNKNOWN"


def source_declaration(directory: Path, span: str, kind: str, source_texts: dict[Path, str]) -> tuple[str, str] | None:
    """Resolve a lowered obligation at its exact native source location.

    Slang reports positions relative to SBY's engine/src. A witness name is
    not an authored label or instance identity. Only an exact declaration of
    the same kind at a consumed source position can recover its label.
    """
    match = re.fullmatch(r"(.+):(\d+)\.(\d+)-(\d+)\.(\d+)", span or "")
    if not match:
        return None
    filename, line, column, end_line, end_column = match.groups()
    line, column, end_line, end_column = map(int, (line, column, end_line, end_column))
    path = (directory / "src" / filename).resolve()
    if path not in source_texts:
        return None
    lines = source_texts[path].splitlines()
    if not (1 <= line <= end_line <= len(lines) and 1 <= column <= len(lines[line - 1])
            and 1 <= end_column <= len(lines[end_line - 1]) + 1):
        return None
    # The native span begins at the label, not at a nearby assertion. Require
    # the complete label and keyword to lie within that reported span.
    fragment = "\n".join(lines[line - 1:end_line])
    stop = sum(len(part) + 1 for part in lines[line - 1:end_line - 1]) + end_column
    declaration = LABELS.match(fragment, column - 1, stop)
    if declaration and declaration[2].upper() == kind:
        return declaration[1], f"{path}:{line}"
    macro = MACROS.match(fragment, column - 1, stop)
    if macro and macro[1] in SUPPORTED and macro[1].split("_")[0] == kind:
        return macro[2], f"{path}:{line}"
    return None


def missing_declarations(rows: list[dict], expected: dict, kind: str,
                         source_texts: dict[Path, str]) -> list[dict]:
    """Check every declared source occurrence, not merely a count of equal leaves."""
    catalog = {}
    for path, text in source_texts.items():
        for label, line in inventory(text, locations=True).items():
            catalog.setdefault(label, set()).add(f"{path}:{line}")
    missing = []
    for label, label_kind in expected.items():
        if label_kind != kind:
            continue
        actual = [row for row in rows if row.get("authored_label") == label]
        locations = catalog.get(label, set())
        if locations:
            for location in sorted(locations - {row.get("declared_source") for row in actual}):
                missing.append({"id": label, "declared_source": location})
        elif not actual:
            missing.append({"id": label})
    return missing


def native_results(directory: Path, mode: str, overall: str, expected: dict,
                   source_texts: dict[Path, str] | None = None) -> list[dict]:
    """Read the SBY native status database and retain property hierarchy and traces."""
    kind = "COVER" if mode == "cover" else "ASSERT"
    source_texts = source_texts or {}
    rows = []
    database = directory / "status.sqlite"
    pointer = directory / "status.path"
    if pointer.is_file():
        candidate = (directory / pointer.read_text().strip()).resolve()
        if not candidate.is_relative_to(directory.resolve()):
            raise ValueError("unexpected external native status database")
        database = candidate
    if not database.is_file() and overall in ("PASS", "FAIL", "UNKNOWN"):
        raise ValueError("native SBY property status database missing")
    if database.is_file():
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            for prop in db.execute("SELECT * FROM task_property WHERE kind=?", (kind,)):
                attempts = [dict(row) for row in db.execute(
                    "SELECT s.*, t.path AS trace_path, t.engine_case AS engine_case "
                    "FROM task_property_status s LEFT JOIN task_trace t ON s.task_trace=t.id "
                    "WHERE s.task_property=? ORDER BY s.id", (prop["id"],))]
                hierarchy = prop["hdlname"] or str(prop["name"])
                name = str(hierarchy)
                native = "UNKNOWN"
                witness = None
                for attempt in attempts:
                    trace = attempt["trace_path"]
                    status = str(attempt["status"]).upper()
                    actual = (directory / trace) if trace else None
                    if actual is not None and not actual.is_file():
                        actual = directory.parent / trace
                    if (actual is not None and actual.is_file() and actual.resolve().is_relative_to(directory.resolve())
                            and attempt["engine_case"] != "induction" and "induct" not in trace and
                            ((mode == "cover" and status == "PASS") or status == "FAIL")):
                        native, witness = status, str(actual.resolve().relative_to(directory.parent.resolve()))
                        break
                    native = status
                # A complete native prove/BMC PASS establishes the objective for
                # every elaborated assertion. Never do this for cover or absent cells.
                if overall == "PASS" and mode != "cover" and witness is None:
                    native = "PASS"
                # Preserve native hierarchy/trace identity even if lowering
                # renamed a statement. Source attribution never invents an
                # instance path, so anonymous covers cannot close companions.
                label = native_label(name)
                declared = source_declaration(directory, prop["src"], kind, source_texts)
                if declared is not None:
                    label, location = declared
                else:
                    location = None
                rows.append({"id": name if label == native_label(name) else f"{label} [{name}]",
                             "authored_label": label, "declared_source": location,
                             "hierarchy": hierarchy, "source": prop["src"],
                             "kind": kind, "native_status": native,
                             "status": normalized(mode, native, overall, witness is not None),
                             "trace": witness, "attempts": attempts,
                             "bounded_status": "PASS" if mode == "bmc" and overall == "PASS" and native == "PASS" else None})
    # Detect dummy macros, missing binds and unsupported/lost obligations.
    for declaration in missing_declarations(rows, expected, kind, source_texts):
        rows.append(dict(declaration, kind=kind, status="NOT_RUN",
                         diagnostic="expected obligation not elaborated at its declared source"))
    return rows


SMT_ENGINE = "smtbmc bitwuzla"
PDR_ENGINE = "abc pdr"
PDR_TOOLS = frozenset(("yosys-abc", "yosys-witness"))
WITNESS_SOLVER = "bitwuzla"
COMMON_TOOLS = frozenset(("yosys", "sby", "bitwuzla", "yosys-smtbmc", "timeout"))

PIN_KEYS = {"yosys": "YOSYS_VERSION", "sby": "SBY_VERSION", "bitwuzla": "BITWUZLA_VERSION"}


def pin_compliance(tools: dict, pins: dict) -> str:
    """Classify observed versions without claiming tool capability or proof success."""
    if any(not tools.get(name, {}).get("version") or
           tools[name].get("version_returncode") != 0 for name in PIN_KEYS):
        return "UNKNOWN"
    return "PINNED" if all(re.search(r"(?<![0-9.])" + re.escape(pins[key]) + r"(?![0-9.])",
                                    tools[name]["version"])
                           for name, key in PIN_KEYS.items()) else "MISMATCH"


def probe_toolchain(folder: Path, lock: Path, allow_unpinned: bool, engine: str = SMT_ENGINE) -> dict:
    """Observe installed tools and the frontend, retaining logs even on refusal."""
    pins = dict(line.split("=", 1) for line in lock.read_text().splitlines()
                if re.fullmatch(r"(?:YOSYS|SBY|BITWUZLA)_VERSION=.+", line))
    tools, logs, missing = {}, [], []
    diagnostic = None
    commands = [("yosys", ["-V"]), ("sby", ["--version"]), ("bitwuzla", ["--version"]),
                ("yosys-smtbmc", ["--help"]), ("timeout", ["--version"])]
    if engine == PDR_ENGINE:
        commands.extend((("yosys-abc", ["-c", "version"]),
                         ("yosys-witness", ["--help"])))
    for name, args in commands:
        # PDR companions belong to the selected Yosys installation.
        # Pass both executable paths to SBY rather than using PATH defaults.
        if name in PDR_TOOLS:
            yosys = tools.get("yosys", {}).get("path")
            exe = shutil.which(str(Path(yosys).resolve().with_name(name))) if yosys else None
        else:
            exe = shutil.which(name)
        if exe is None:
            missing.append(name)
            logs.append(f"{name}: executable missing")
            continue
        exe = str(Path(exe).absolute())
        tool = tools[name] = {"path": exe, "sha256": digest(Path(exe))}
        try:
            version = ExecutionContext.current().processes.run([exe, *args], capture_output=True, text=True, timeout=15, check=False)
            output = version.stdout + version.stderr
            lines = output.strip().splitlines()
            observed = (next((line for line in lines if "UC Berkeley" in line), "")
                        if name == "yosys-abc" else (lines or [""])[0])
            tool.update(version=observed, version_returncode=version.returncode)
            logs.append(f"{exe} {' '.join(args)} (exit {version.returncode})\n{output}")
        except (OSError, subprocess.SubprocessError) as exc:
            tool.update(version="", version_returncode=None)
            logs.append(f"{exe} {' '.join(args)}: {exc}")
    compliance = pin_compliance(tools, pins)
    frontend = "NOT_CHECKED"
    if missing:
        diagnostic = ("TOOL_MISSING", "required FORMAL executables missing: " + ", ".join(missing))
    elif engine == PDR_ENGINE and any(not tools[name].get("version") or
                                       tools[name].get("version_returncode") != 0 for name in PDR_TOOLS):
        diagnostic = ("VERSION_UNKNOWN", "cannot identify the PDR companion tools (ABC and witness)")
    elif compliance == "UNKNOWN":
        diagnostic = ("VERSION_UNKNOWN", "cannot determine all pinned tool versions")
    elif compliance != "PINNED" and not allow_unpinned:
        mismatches = [f"{name}: expected {pins[key]}, observed {tools[name]['version']}"
                      for name, key in PIN_KEYS.items()
                      if not re.search(r"(?<![0-9.])" + re.escape(pins[key]) + r"(?![0-9.])", tools[name]["version"])]
        diagnostic = ("PIN_MISMATCH", "; ".join(mismatches) + "; use --allow-unpinned for diagnostics only")
    else:
        # SBY constructs shell commands for native executable paths. Refuse
        # shell metacharacters instead of passing an ambiguous executable name.
        if any(not re.fullmatch(r"[A-Za-z0-9_./+:-]+", tools[name]["path"])
               for name in tools if name in ({"yosys", "yosys-smtbmc"} | PDR_TOOLS)):
            diagnostic = ("UNSAFE_TOOL_PATH", "unsupported Yosys/SMTBMC/PDR companion executable path")
        else:
            for candidate, flags in (("BUILTIN", []), ("PLUGIN", ["-m", "slang"])):
                argv = [tools["yosys"]["path"], "-Q", "-T", *flags, "-p", "help read_slang"]
                try:
                    probe = ExecutionContext.current().processes.run(argv, capture_output=True, text=True, timeout=15, check=False)
                    output = probe.stdout + probe.stderr
                    logs.append(f"{' '.join(argv)} (exit {probe.returncode})\n{output}")
                    if (probe.returncode == 0 and re.search(r"\bread_slang\b", output)
                            and not re.search(r"no such command|unknown command|command not found", output, re.I)):
                        frontend = candidate
                        break
                except (OSError, subprocess.SubprocessError) as exc:
                    logs.append(f"{' '.join(argv)}: {exc}")
            if frontend == "NOT_CHECKED":
                frontend = "UNAVAILABLE"
                diagnostic = ("FRONTEND_UNAVAILABLE", "Yosys read_slang unavailable (built-in and plugin probes failed)")
            elif frontend == "PLUGIN" and not allow_unpinned:
                diagnostic = ("UNPINNED_FRONTEND", "external slang plugin is not pinned; use --allow-unpinned for diagnostics only")
    (folder / "preflight.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    result = {"tools": tools, "pins": {name: pins[key] for name, key in PIN_KEYS.items()},
              "toolchain_status": compliance, "frontend": frontend,
              "execution_policy": "DIAGNOSTIC" if allow_unpinned else "PINNED_ONLY"}
    if diagnostic:
        result.update(diagnostic_code=diagnostic[0], diagnostic=diagnostic[1])
    return result


def backend_diagnostic(text: str) -> str:
    """Distinguish a reported SVA limitation from generic backend failure."""
    if any(re.search(r"\b(?:error|sorry|fatal)\b", line, re.I)
           and re.search(r"\b(?:unsupported|not supported|not implemented|unimplemented)\b", line, re.I)
           and re.search(r"\b(?:SVA|concurrent assertion|concurrent property)\b", line, re.I)
           for line in text.splitlines()):
        return "UNSUPPORTED_SVA"
    return "BACKEND_ERROR"


def native_error_excerpt(folder: Path, output: str) -> str:
    """Keep the actual native error in the result, not only a log pointer."""
    lines = []
    for path in (folder / "engine/model/design.log", folder / "engine/logfile.txt"):
        if path.is_file():
            lines.extend(path.read_text(encoding="utf-8", errors="replace").splitlines())
    lines.extend(output.splitlines())
    errors = [line.strip() for line in lines if re.search(
        r"\b(?:error|fatal|exception|traceback|failed|unsupported|not supported)\b", line, re.I)]
    return "\n".join(dict.fromkeys(errors[-12:] or [line for line in lines[-12:] if line.strip()]))[-4000:]


def write_job(folder: Path, top: str, files: tuple[Path, ...], includes: tuple[Path, ...],
              mode: str, depth: int, timeout: int, multiclock: bool, frontend: str,
              engine: str = SMT_ENGINE) -> Path:
    """Write the SBY script and a Slang command file using its own argument grammar."""
    if engine not in (SMT_ENGINE, PDR_ENGINE) or (engine == PDR_ENGINE and (mode != "prove" or multiclock)):
        raise ValueError("unsupported formal engine/mode/clock combination")
    # Yosys splits script arguments before invoking read_slang and preserves quote
    # characters. Slang itself understands quoted paths in command files (-F).
    # Avoid comments, environment expansion, list separators and glob patterns.
    for path in (*files, *includes):
        if (not path.is_absolute() or any(ord(c) < 32 or c in '\"\'\\;#$,*?[]' for c in str(path))
                or "..." in path.parts):
            raise ValueError(f"unsupported formal source path: {path}")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", top):
        raise ValueError(f"unsupported formal top: {top}")
    # Slang reads quoted paths in its own command file; Yosys sees only -F.
    (folder / "sources.f").write_text(templates.render("dv/rtl/formal/sources.f.j2",
        includes=includes, files=files), encoding="utf-8")
    job = folder / "job.sby"
    job.write_text(templates.render("dv/rtl/formal/sby.sby.j2", top=top, mode=mode,
        depth=depth, timeout=timeout, multiclock=multiclock, frontend=frontend, engine=engine,
        aigsmt=WITNESS_SOLVER if engine == PDR_ENGINE else None), encoding="utf-8")
    return job


def run_job(folder: Path, top: str, files: tuple[Path, ...], includes: tuple[Path, ...],
            expected: dict, mode: str, depth: int, timeout: int, multiclock: bool, lock: Path,
            allow_unpinned: bool = False, obligation_sources: tuple[Path, ...] = (),
            engine: str = SMT_ENGINE) -> dict:
    """Run one native SBY job and persist actual preflight, proof and search observations."""
    folder.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    kind = "COVER" if mode == "cover" else "ASSERT"
    result = {"mode": mode, "backend": "sby", "engine": engine,
              "requested_depth": depth, "bounded_steps": None, "timeout_s": timeout,
              "top": top, "multiclock": multiclock, "returncode": None,
              "native_status": "ERROR", "properties": [], "assumptions": [],
              "missing_assumptions": [], "engine_started": False}
    source_texts = {}
    try:
        # One source snapshot drives both assertion and assumption reconciliation.
        source_texts = {path.resolve(): path.read_text(encoding="utf-8") for path in obligation_sources}
        if engine not in (SMT_ENGINE, PDR_ENGINE) or (engine == PDR_ENGINE and (mode != "prove" or multiclock)):
            result.update(diagnostic_code="UNSUPPORTED_STRATEGY", diagnostic="unsupported formal engine/mode/clock combination")
            return result
        result.update(probe_toolchain(folder, lock, allow_unpinned, engine))
        if result.get("diagnostic_code"):
            return result
        try:
            job = write_job(folder, top, files, includes, mode, depth, timeout, multiclock, result["frontend"], engine)
        except ValueError as exc:
            result.update(diagnostic_code="UNSAFE_SOURCE_PATH", diagnostic=str(exc))
            return result
        tools = result["tools"]
        argv = [tools["timeout"]["path"], "--kill-after=5", str(timeout + 30), tools["sby"]["path"],
                "--yosys", tools["yosys"]["path"], "--smtbmc", tools["yosys-smtbmc"]["path"]]
        if engine == PDR_ENGINE:
            argv.extend(("--abc", tools["yosys-abc"]["path"],
                         "--witness", tools["yosys-witness"]["path"]))
        argv.extend(("-d", "engine", job.name))
        result["command"] = argv
        try:
            process = ExecutionContext.current().processes.run(argv, cwd=folder, capture_output=True, text=True,
                                  timeout=timeout + 45, check=False)
            result["engine_started"] = True
            output = process.stdout + process.stderr
            result["returncode"] = process.returncode
        except subprocess.TimeoutExpired as exc:
            # subprocess returns bytes for partial output even in text mode.
            output = "".join(part.decode(errors="replace") if isinstance(part, bytes) else part or ""
                             for part in (exc.stdout, exc.stderr))
            result.update(engine_started=True, native_status="TIMEOUT", diagnostic_code="OUTER_TIMEOUT",
                          diagnostic="outer subprocess timeout exceeded")
            (folder / "tool.log").write_text(output, encoding="utf-8")
            return result
        (folder / "tool.log").write_text(output, encoding="utf-8")
        engine = folder / "engine"
        status = engine / "status"
        tokens = status.read_text().split() if status.is_file() else []
        overall = tokens[0].upper() if tokens else "ERROR"
        result["sby_status"] = overall
        if process.returncode in (124, 137):
            overall = "TIMEOUT"
        elif process.returncode != 0 and overall == "PASS":
            overall = "ERROR"
        elif overall not in ("PASS", "FAIL", "UNKNOWN", "TIMEOUT", "ERROR", "CANCELLED"):
            overall = "ERROR"
        result["native_status"] = overall
        result["bounded_steps"] = depth if mode == "bmc" and overall == "PASS" else None
        if overall in ("ERROR", "CANCELLED"):
            model_log = engine / "model/design.log"
            diagnostic_text = model_log.read_text(errors="replace") if model_log.is_file() else ""
            result.update(diagnostic_code=backend_diagnostic(diagnostic_text + "\n" + output),
                          diagnostic="native backend did not complete; inspect tool.log and engine/model/design.log",
                          native_error=native_error_excerpt(folder, output))
        result["properties"] = native_results(engine, mode, overall, expected, source_texts)
        # SBY's result database excludes assumptions: inspect the elaborated model.
        model = engine / "model/design.json"
        if model.is_file():
            for module in json.loads(model.read_text())["modules"]:
                for sort in module["cell_sorts"]:
                    for cell in sort["cells"]:
                        if sort["type"] == "$assume" or (sort["type"] == "$check" and
                               cell.get("parameters", {}).get("FLAVOR") == "assume"):
                            attributes = cell.get("attributes", {})
                            hierarchy = attributes.get("hdlname", cell["name"])
                            span = attributes.get("src", "")
                            declared = source_declaration(engine, span, "ASSUME", source_texts)
                            label, location = declared or (native_label(hierarchy), None)
                            result["assumptions"].append({"name": cell["name"], "authored_label": label,
                                "declared_source": location, "source": span, "hierarchy": hierarchy})
        elif overall == "PASS":
            raise ValueError("native elaborated model missing")
        result["missing_assumptions"] = [row["id"] + (f" @ {row['declared_source']}" if row.get("declared_source") else "")
            for row in missing_declarations(result["assumptions"], expected, "ASSUME", source_texts)]
        if result["missing_assumptions"] and overall not in ("ERROR", "CANCELLED", "TIMEOUT"):
            result.update(native_status="ERROR", diagnostic_code="MISSING_ASSUMPTIONS",
                          diagnostic="expected assumptions not elaborated: " + ", ".join(result["missing_assumptions"]))
            for row in result["properties"]:
                row["status"] = "NOT_RUN"
                row["bounded_status"] = None
        if not result["properties"] and overall == "PASS":
            result.update(native_status="ERROR", diagnostic_code="NO_OBLIGATIONS",
                          diagnostic="no elaborated obligations for selected mode")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, sqlite3.Error, KeyError, TypeError, IndexError) as exc:
        result.update(native_status="ERROR", diagnostic_code=result.get("diagnostic_code", "NATIVE_RESULT_ERROR"),
                      diagnostic=str(exc), properties=[])
    finally:
        if result["native_status"] in ("ERROR", "CANCELLED", "TIMEOUT") and not result["properties"]:
            result["properties"] = [dict(declaration, kind=kind, status="NOT_RUN",
                                         diagnostic=result.get("diagnostic", "no native elaborated obligation"))
                                    for declaration in missing_declarations([], expected, kind, source_texts)]
        if result.get("diagnostic"):
            message = result["diagnostic"]
            if result.get("native_error"):
                message += "\n" + result["native_error"]
            (folder / "diagnostic.txt").write_text(message + "\n", encoding="utf-8")
        result["elapsed_s"] = time.monotonic() - start
    return result
