"""Build offline RTL report explorers from sealed recorded vectors and control events.

These are derived HTML artifacts, not verification results or terminal rendering.
The runtime scoreboard remains authoritative; ordinal previews do not replay it.
"""
from __future__ import annotations

from html import escape
import json
import os
from pathlib import Path
from flexsoc.tasks.config.context import Workspace
from flexsoc.tasks.core.evidence.store import EvidenceStore, evidence_state
from flexsoc.reporting.core import embedded_json
from flexsoc.templates.engine import templates
from .contract import RTLTestsResult
from .verification import RTLVerification


MAX_RECORDS = 20_000
MAX_EVENTS = 100_000
MAX_LINE = 1024 * 1024
MAX_BYTES = 16 * 1024 * 1024


def recorded_rows(path: Path, limit: int, decode):
    """Decode a bounded prefix, explicitly marking truncation without reading a huge dump."""
    rows = []
    consumed = 0
    with path.open(encoding="utf-8") as stream:
        for _ in range(limit):
            line = stream.readline(MAX_LINE + 1)
            if not line:
                return rows, False
            if len(line) > MAX_LINE:
                raise ValueError(f"oversized record: {path.name}")
            consumed += len(line.encode("utf-8"))
            if consumed > MAX_BYTES:
                return rows, True
            rows.append(decode(line))
        return rows, bool(stream.read(1))


def vector_records(path: Path, fields: dict[str, int]):
    """Read exact integer bit patterns and reject invalid widths or malformed records."""
    if not fields or any(type(width) is not int or not 1 <= width <= 4096
                         for width in fields.values()):
        raise ValueError("invalid recorded vector fields")

    def decode(line):
        """Convert one scalar hex or structured JSON record to exact decimal strings."""
        record = ({next(iter(fields)): int(line, 16)} if path.suffix == ".vec"
                  else json.loads(line))
        if not isinstance(record, dict) or set(record) != set(fields):
            raise ValueError(f"invalid fields in {path.name}")
        if any(type(value) is not int or not 0 <= value < (1 << fields[name])
               for name, value in record.items()):
            raise ValueError(f"invalid bit pattern in {path.name}")
        return [str(record[name]) for name in fields]

    return recorded_rows(path, MAX_RECORDS, decode)


def embedded_data(data: dict) -> str:
    """Embed JSON inertly; authored text cannot terminate the script element."""
    return '<script type="application/json">' + embedded_json(data) + '</script>'


def explorers(output: Path, sealed: set[Path]) -> str:
    """Render selectable streams and CSR operations using only Evidence-owned artifacts."""
    config_path, trace_path = output / "config.json", output / "control.jsonl"
    parts = []
    events, events_truncated = [], False
    if trace_path in sealed:
        try:
            events, events_truncated = recorded_rows(trace_path, MAX_EVENTS, json.loads)
            if any(not isinstance(event, dict) for event in events):
                raise ValueError("invalid control event")
        except (OSError, ValueError, TypeError) as exc:
            parts.append(f'<p>Control explorer unavailable: {escape(str(exc))}</p>')
            events = []
    if config_path in sealed:
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
            vectors = config.get("vectors", {})
            if not isinstance(vectors, dict):
                raise ValueError("invalid recorded vector metadata")
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            parts.append(f'<p>Stream explorer unavailable: {escape(str(exc))}</p>')
            vectors = {}
        for name, info in sorted(vectors.items()):
            try:
                fields = info["fields"]
                suffix = {"hex": ".vec", "jsonl": ".jsonl"}[info["format"]]
                records, truncated, times = {}, [], {}
                numerical = output / "expected" / f"{name}.numeric.jsonl" in sealed
                if numerical:
                    parts.append(f'<p>Numerical reference — {escape(name)}: see the sealed '
                                 'numerical expectations and comparison policy below. '
                                 'Raw actual codes are shown without an expected overlay.</p>')
                for category in ("inputs", "requested", "accepted", "expected", "actual"):
                    if numerical and category == "expected":
                        continue
                    path = output / category / (name + suffix)
                    if path not in sealed:
                        continue
                    records[category], limited = vector_records(path, fields)
                    if limited:
                        truncated.append(category)
                if not records:
                    continue
                for category, operation in (("accepted", "input_accepted"), ("actual", "output_observed")):
                    if category not in records:
                        continue
                    relevant = (e for e in events if e.get("op") == operation and e.get("interface") == name)
                    # Only associate times with matching payloads. Expected vectors have no time.
                    stamps = []
                    for row, event in zip(records[category], relevant):
                        payload = event.get("payload", {})
                        stamps.append(str(event["time_ps"]) if isinstance(payload, dict)
                                      and all(str(payload.get(key)) == value for key, value in zip(fields, row))
                                      and "time_ps" in event else None)
                    times[category] = stamps
                data = {"fields": fields, "records": records, "times": times}
                counts = ", ".join(f"{key}: {len(rows):,}" for key, rows in records.items())
                limit = (" Prefix only (truncated: " + ", ".join(truncated) + ")." if truncated else "")
                parts.append(f'<details class="stream-explorer"><summary>Stream Explorer — {escape(name)}</summary>'
                             f'<p>{escape(counts + limit)} Full original vectors remain linked below. '
                             'Comparison is by recorded ordinal, not a second scoreboard.</p>'
                             + embedded_data(data) + '<div class="explorer-content"></div></details>')
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                parts.append(f'<p>Stream Explorer — {escape(name)} unavailable: {escape(str(exc))}</p>')
    if trace_path in sealed:
        csr = [{key: str(event.get(key, "")) for key in ("seq", "time_ps", "op", "register", "address", "value", "mask", "phase")}
               for event in events if event.get("op") in {"csr_read", "csr_write"}]
        if csr:
            parts.append('<details class="csr-explorer"><summary>CSR Explorer</summary>'
                         f'<p>{len(csr):,} recorded CSR operations.'
                         + (' Control trace prefix only.' if events_truncated else '')
                         + ' Values and addresses are raw integer values; timestamps are in ps.</p>'
                         + embedded_data({"rows": csr}) + '<div class="explorer-content"></div></details>')
        measurements = {}
        invalid = 0
        for event in events:
            if event.get("op") != "measurement":
                continue
            name = event.get("name")
            value, minimum, maximum = (event.get(key) for key in ("actual", "minimum", "maximum"))
            if (not isinstance(name, str) or any(type(x) is not int for x in (value, minimum, maximum))
                    or minimum > maximum):
                invalid += 1
                continue
            key = (name, minimum, maximum)
            row = measurements.setdefault(key, [0, 0, value, value])
            row[0] += 1
            row[1] += int(not minimum <= value <= maximum)
            row[2] = min(row[2], value)
            row[3] = max(row[3], value)
        if measurements or invalid:
            rows = []
            for (name, minimum, maximum), (count, failures, low, high) in sorted(measurements.items()):
                status = "FAIL" if failures else "PASS"
                cells = (name, f"{minimum} .. {maximum}", f"{low} .. {high}", count, failures)
                rows.append("<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in cells)
                            + f'<td class="{status}">{status}</td></tr>')
            warning = (" Control trace prefix only." if events_truncated else "")
            if invalid:
                warning += f" {invalid} malformed measurement events omitted."
            parts.append('<details><summary>Measured acceptance criteria</summary>'
                         '<p>Observed values grouped by authored inclusive bounds; '
                         'the recorded scoreboard remains authoritative.' + escape(warning) + '</p>'
                         '<div class="scroll-table"><table><thead><tr><th>Metric</th><th>Bounds</th>'
                         '<th>Observed range</th><th>Checks</th><th>Outside bounds</th><th>Result</th>'
                         '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div></details>')
    return ''.join(parts)


class RTLVerificationReport:
    """Publish an explicit offline snapshot, independently of native execution."""

    def __init__(self, verification: RTLVerification):
        """Select recorded observations without executing a scenario."""
        self.verification = verification

    def write(self) -> RTLTestsResult:
        """Publish a self-contained HTML index of verified recorded results.

        The report never imports scenarios or runs a simulator. Stale input
        evidence is identified as such; altered outputs are not displayed.
        Original large files remain linked rather than copied into the report.
        """
        from html import escape
        from urllib.parse import quote
        from datetime import datetime, timezone

        req = self.verification.request
        names = self.verification.names()
        if req.test is not None and req.test not in names:
            raise ValueError(f"unknown RTL scenario: {req.test}")
        buses = self.verification.interfaces()
        folder = self.verification.root / "reports" / req.interface
        destination = folder / (f"scenario-{req.test}.html" if req.test else "index.html")
        # Reject any symlink on the destination path before mkdir/write.
        for path in (destination, *destination.parents):
            if path == self.verification.run_dir:
                break
            if path.is_symlink():
                raise ValueError(f"unsafe HTML report path: {path}")
        evidence = EvidenceStore(self.verification.run_dir)
        tracked = self.verification.inputs(*self.verification.source_files(), Workspace(self.verification.run_dir).metadata / "settings.json")
        sections, rows = [], []
        statuses = []
        stale_count = 0
        seconds = []
        sizes = []

        def table(items):
            """Escape all data, including authored identifiers and diagnostics."""
            return "<table>" + "".join(f"<tr><th>{escape(str(key))}</th><td>{escape(str(value))}</td></tr>"
                                      for key, value in items) + "</table>"

        def link(path):
            """Link an existing verified artifact relative to the generated HTML."""
            return quote(os.path.relpath(path, folder), safe="/")

        def details(path, key):
            """Read a bounded preview and provide a link to the complete artifact."""
            with path.open("r", encoding="utf-8", errors="replace") as stream:
                text = stream.read(16000)
                truncated = bool(stream.read(1))
            return (f'<details><summary>{escape(key)}</summary><p><a href="{link(path)}">Open original</a> '
                    f'({path.stat().st_size:,} bytes)</p><pre>{escape(text)}</pre>'
                    + ("<p>Preview truncated; open original for the full file.</p>" if truncated else "")
                    + "</details>")

        for bus in buses:
            for name in ((req.test,) if req.test else names):
                output = self.verification.target(bus).parent.parent / "results" / name
                entry = evidence.inspect_one(self.verification.execution_stage(bus, name))
                record = output / "run.json"
                current = evidence_state(entry.freshness, entry.integrity, present=entry.state != "MISSING")
                record_key = record.relative_to(self.verification.run_dir).as_posix()
                data = None
                if output.is_symlink() or output.parent.is_symlink():
                    state, reason = "CORRUPT", "Unsafe result path"
                elif not record.exists() and entry.state == "MISSING":
                    state, reason = "NOT_RUN", "No recorded execution"
                elif (current not in {"CLEAN", "STALE"} or record_key not in entry.outputs
                      or set(entry.changes) & set(entry.outputs)):
                    state, reason = "CORRUPT", "Execution artifacts missing or altered"
                else:
                    data = json.loads(record.read_text(encoding="utf-8"))
                    state, reason = data["status"], data.get("reason", "")
                    # Consume the exact Evidence seal and outputs, not untracked files.
                    for key in (*entry.inputs, *entry.outputs):
                        path = self.verification.run_dir / key
                        if path.is_file() and not path.is_symlink():
                            tracked[key] = path
                    for path in (entry.record, entry.record.with_suffix(".sha256")):
                        tracked[path.relative_to(self.verification.run_dir).as_posix()] = path
                statuses.append(state)
                stale_count += current == "STALE"
                anchor = escape(f"{bus}-{name}", quote=True)
                rows.append(f'<tr data-case-row="{anchor}" data-outcome="{escape(state)}"><td><a href="#{anchor}">{escape(bus)} / {escape(name)}</a></td>'
                            f'<td class="{escape(state)}">{escape(state)}</td><td>{escape(current)}</td></tr>')
                body = table((("Result", state), ("Evidence", current), ("Reason", reason or "—")))
                if data is not None:
                    m = data.get("metrics", {})
                    if "execution_seconds" in m:
                        seconds.append(m["execution_seconds"])
                    if "results_bytes" in m:
                        sizes.append(m["results_bytes"])
                    body += table([(key, data.get(key, "—")) for key in ("seed", "simulator", "coverage", "exit_code",
                                 "inputs_applied", "checks_executed", "checks_failed", "transactions_completed")])
                    body += '<h3>Measured execution</h3>' + table([
                        ("Execution seconds", m.get("execution_seconds", "Not recorded")),
                        ("Simulation time (ps)", m.get("simulation_time_ps", "Not recorded")),
                        ("Result bytes", m.get("results_bytes", "Not recorded")),
                        ("Build cache bytes", m.get("build_bytes", "Not recorded")),
                        ("CSR operations", m.get("csr_operations", "Not recorded")),
                        *m.get("scoreboard", {}).items(),
                        *((category, counts) for category, counts in m.get("vectors", {}).items())])
                    # Explorers consume only the same sealed artifacts as the report.
                    body += explorers(output, {self.verification.run_dir / key for key in entry.outputs})
                    for key in sorted(entry.outputs):
                        path = self.verification.run_dir / key
                        if not path.is_relative_to(output):
                            continue
                        label = path.relative_to(output).as_posix()
                        if path.suffix in {".json", ".jsonl", ".xml", ".vec", ".log"}:
                            body += details(path, label)
                        else:
                            body += f'<p><a href="{link(path)}">{escape(label)}</a> ({path.stat().st_size:,} bytes)</p>'
                sections.append(f'<section id="{anchor}"><h2>{escape(bus)} / {escape(name)}</h2>{body}</section>')
            # Coverage is an interface-wide aggregate, not a per-test percentage.
            # Consume its sealed report only, without invoking CoverageTask.
            coverage_path = self.verification.root / "coverage" / bus / "summary.json"
            cov = evidence.inspect_one(f"dv/rtl/coverage/{bus}")
            if cov.state != "MISSING":
                key = coverage_path.relative_to(self.verification.run_dir).as_posix()
                if (cov.integrity == "VERIFIED" and key in cov.outputs and not set(cov.changes) & set(cov.outputs)):
                    cov_data = json.loads(coverage_path.read_text(encoding="utf-8"))
                    # Newly instrumented scenarios can make an aggregate stale even
                    # when the previously merged databases have not changed.
                    fresh_names = []
                    for name in names:
                        candidate = self.verification.target(bus).parent.parent / "results" / name / "run.json"
                        ex = evidence.inspect_one(self.verification.execution_stage(bus, name))
                        db = candidate.parent / "coverage.dat"
                        if (ex.integrity == "VERIFIED" and ex.freshness == "CLEAN" and
                            candidate.relative_to(self.verification.run_dir).as_posix() in ex.outputs and
                            db.relative_to(self.verification.run_dir).as_posix() in ex.outputs and db.is_file()):
                            prior = json.loads(candidate.read_text(encoding="utf-8"))
                            if prior.get("coverage") and prior.get("status") == "PASS":
                                fresh_names.append(name)
                    freshness = "CLEAN" if cov.freshness == "CLEAN" and sorted(cov_data["scenarios"]) == sorted(fresh_names) else "STALE"
                    body = table((("Result", cov_data["status"]), ("Freshness", freshness),
                                  ("Scenarios", ", ".join(cov_data["scenarios"]))))
                    body += table((kind, f"{v['hit']} / {v['total']} ({v['percent']}%)")
                                  for kind, v in sorted(cov_data["types"].items()))
                    body += f'<p><a href="{link(coverage_path)}">Coverage summary JSON</a></p>'
                    tracked[key] = coverage_path
                    for path in (cov.record, cov.record.with_suffix(".sha256")):
                        tracked[path.relative_to(self.verification.run_dir).as_posix()] = path
                else:
                    body = "<p>Coverage Evidence missing or altered.</p>"
                sections.append(f'<section><h2>{escape(bus)} — aggregate coverage</h2>{body}</section>')
            else:
                sections.append(f'<section><h2>{escape(bus)} — aggregate coverage</h2><p>No aggregate recorded. Run fx coverage --run after instrumented simulations.</p></section>')
        total = len(statuses)
        counts = {state: statuses.count(state) for state in sorted(set(statuses))}
        # A report is an explicit snapshot; do not imply later runs update it.
        heading = table([("Scenario/interface cases", total), *counts.items(), ("Stale Evidence", stale_count),
                         ("Recorded execution seconds (sum)", f"{sum(seconds):.3f}" if seconds else "Not recorded"),
                         ("Recorded result bytes (sum)", sum(sizes) if sizes else "Not recorded")])
        # Current authored sources are explicitly distinguished from recorded
        # execution inputs. A report spanning multiple attempts is not a source archive.
        sources = []
        for source_root, suffixes in ((self.verification.run_dir / "design/model", {".py", ".c", ".h", ".m"}),
                                      (self.verification.run_dir / "design/rtl/core", {".sv", ".svh"}),
                                      (self.verification.root / "scenarios", {".py"})):
            for path in sorted(source_root.rglob("*")):
                if (path.suffix not in suffixes or not path.is_file() or
                        any(parent.is_symlink() for parent in (path, *path.parents)) or
                        not path.resolve().is_relative_to(self.verification.run_dir)):
                    continue
                key = path.relative_to(self.verification.run_dir).as_posix()
                tracked[key] = path
                sources.append(f'<div data-source-path="{escape(key, quote=True)}">{details(path, key)}</div>')
        guide = """<section id="guide" class="review-guide"><h2>Verification Explorer guide</h2>
          <h3>Start with the execution matrix</h3><p>Filter interface/scenario pairs by name and outcome.
          PASS is a recorded functional result, not a formal proof. CLEAN describes hashes, not correctness.
          A stale result belongs to a previous input revision; regenerate this snapshot after a new run.</p>
          <h3>Compare transactions</h3><p>Open a scenario and its Stream Explorer. Select the stream, field,
          expected/actual or another recorded category, signed or unsigned encoding, and fractional bits.
          Q15 values divide signed codes by 32768. Index comparison is an ordinal preview, not a second scoreboard.
          Use the range controls to focus on a mismatch. Scatter Y selects a second field for complex I/Q.</p>
          <h3>Inspect CSR and waveform</h3><p>CSR Explorer shows recorded bus events and timestamp information.
          Use the original FST/VCD link or fx rtest --wave with --itf, --test and --wave-layout to inspect the
          actual signal history. Internal state is not reconstructed from a Python model.</p>
          <h3>Review design and coverage</h3><p>The Source Browser shows current authored sources, not an
          archived revision of each attempt. Interface-wide aggregate coverage is not per-scenario closure.
          Use fx coverage --show for point-level analysis. Model results are available through fx mtest --report.</p>
          <h3>Review a scenario</h3><p>Choose an authored scenario and inspect its recorded checks, stream
          timestamps, CSR snapshots and original vectors. Interpret the numerical encoding using the
          scenario contract; do not infer missing data or treat a PASS badge as system qualification.</p></section>"""
        document = ("<!doctype html><html lang='en' data-theme='dark'><head><meta charset='utf-8'>"
                    "<meta name='viewport' content='width=device-width'><title>FlexSoC RTL verification report</title>"
                    + templates.render("dv/rtl/functional/report/review.css.j2") + "</head><body>"
                    "<nav class='review-nav'><strong>FlexSoC / RTL verification</strong>"
                    "<a href='#overview'>Overview</a><a href='#cases'>Tests</a><a href='#sources'>Sources</a>"
                    "<a href='#guide'>Guide</a><button type='button' id='review-theme'>Light theme</button></nav>"
                    f"<h1>{escape(self.verification.top)} · RTL Verification Explorer</h1><p class='muted'>Snapshot: {datetime.now(timezone.utc).isoformat()} UTC. "
                    "Regenerate after a new run; XML remains the machine-readable result.</p>"
                    "<noscript>Interactive explorers require local JavaScript. Original artifact links remain available.</noscript>"
                    "<section id='overview'><h2>Overview</h2>" + heading + "</section>"
                    "<section id='cases'><h2>Execution matrix</h2><div class='review-controls'>"
                    "<label>Search scenarios <input id='case-search' type='search'></label>"
                    "<label>Outcome <select id='case-outcome'><option value='all'>All outcomes</option>"
                    + "".join(f"<option value='{escape(state, quote=True)}'>{escape(state)}</option>" for state in counts)
                    + "</select></label></div><div class='scroll-table'><table><tr><th>Scenario</th><th>Result</th><th>Evidence</th></tr>"
                    + "".join(rows) + "</table></div></section>" + "".join(sections)
                    + "<section id='sources' class='review-sources'><h2>Source Browser</h2>"
                      "<p>Current authored source previews; not historical execution snapshots.</p>"
                      "<label>Filter paths <input id='source-search' type='search'></label>" + "".join(sources) + "</section>"
                    + guide + "<footer>FlexSoC · Read-only review of recorded results. Regenerate after executing new tests or editing inputs.</footer>"
                    + templates.render("dv/rtl/functional/report/explorer.js.j2")
                    + templates.render("dv/rtl/functional/report/review.js.j2") + "</body></html>")
        folder.mkdir(parents=True, exist_ok=True)
        evidence.write(destination, document.encode("utf-8"))
        # A report has its own output record; it cannot change execution Evidence.
        entry = EvidenceStore(self.verification.run_dir).publish("record", f"dv/rtl/reports/{req.interface}/{'scenario-' + req.test if req.test else 'index'}", tracked, self.verification.inputs(destination))
        return RTLTestsResult(self.verification.top, "report", req.interface, "cocotb", self.verification.root,
                              (destination,), status="GENERATED", test=req.test, html_report=destination,
                              evidence_state=evidence_state(entry.freshness, entry.integrity),
                              freshness=entry.freshness, integrity=entry.integrity)
