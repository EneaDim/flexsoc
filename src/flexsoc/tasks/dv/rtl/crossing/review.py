"""Persist explicit engineering decisions separately from technical screening.

A decision applies to an exact sealed technical snapshot, never to a future
crossing which happens to have the same display ID.
"""
from datetime import datetime, timezone
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path

from flexsoc.tasks.core.evidence.store import EvidenceStore

DIMENSIONS = ("assessment", "obligations", "coverage")


def review_targets(details: dict) -> list[dict]:
    """Inventory every outstanding review, obligation, and coverage exclusion."""
    targets = []

    def add(dimension, identifier, check, description, item=None, blocked=False):
        """Retain the source locations and original property for a decision."""
        targets.append({"key": f"{dimension}:{identifier}", "id": identifier,
                        "dimension": dimension, "check": check, "description": description,
                        "blocked": blocked, "finding_id": (item or {}).get("finding_id", identifier), "rtl_trace": (item or {}).get("rtl_trace", {})})

    for check in details.get("checks", ()):
        identifier = check["id"]
        if check["coverage"] not in {"COMPLETE", "NOT_APPLICABLE"}:
            add("coverage", identifier, identifier,
                f"{check['name']}: {check['coverage']} {check.get('coverage_scope', '')}".strip())
        for index, item in enumerate(check["findings"], 1):
            target = item.get("crossing_id", f"{identifier}-F{index:03d}")
            status = "FAIL" if item["status"] == "FAIL" else item.get("assessment", item["status"])
            if status in {"REVIEW", "FAIL"}:
                add("assessment", target, identifier, item.get("assessment_reason", item["message"]),
                    item, blocked=status == "FAIL")
            obligation = item.get("assessment_obligation") or item.get("obligation")
            if obligation or item.get("obligation_status") in {"OPEN", "CORRECTION_REQUIRED"}:
                add("obligations", target, identifier, obligation or "Resolve recorded obligation", item,
                    blocked=status == "FAIL" or item.get("obligation_status") == "CORRECTION_REQUIRED")
            if item.get("crossing_id") and item.get("assessment_coverage") != "COMPLETE":
                add("coverage", target, identifier, item.get("assessment_coverage", "Unestablished path coverage"), item)
        if check["status"] == "FAIL" and not any(t["check"] == identifier and t["blocked"] for t in targets):
            add("assessment", identifier, identifier, "Recorded technical failure", blocked=True)
        if check["status"] == "REVIEW" and not check["findings"] and check["coverage"] == "COMPLETE":
            add("assessment", identifier, identifier, "Unresolved rule review")
    if details.get("limitations"):
        add("coverage", "ANALYSIS", "", f"{len(details['limitations'])} extraction diagnostics; inspect complete report")
        targets[-1]["diagnostics"] = details["limitations"]
    return targets


def pack_ledger(events: list[dict]) -> dict:
    """Store each distinct historical RTL trace once, without changing decisions."""
    traces, indices, packed = [], {}, []
    for event in events:
        observations = []
        for row in event["observations"]:
            if "rtl_trace" not in row:
                observations.append(dict(row))
                continue
            trace = row["rtl_trace"]
            encoded = json.dumps(trace, sort_keys=True, separators=(",", ":")).encode()
            digest = hashlib.sha256(encoded).digest()
            index = indices.get(digest)
            if index is None or traces[index] != trace:
                index = len(traces)
                indices[digest] = index
                traces.append(trace)
            observations.append({**{key: value for key, value in row.items() if key != "rtl_trace"},
                                 "rtl_trace_index": index})
        packed.append({**event, "observations": observations})
    return {"schema": 2, "traces": traces, "events": packed}


def unpack_ledger(ledger: dict) -> list[dict]:
    """Read both historical inline traces and the lossless compact ledger."""
    events = ledger["events"]
    if not isinstance(events, list) or ledger["schema"] not in (1, 2):
        raise ValueError("unsupported review ledger")
    if ledger["schema"] == 1:
        return events
    traces = ledger["traces"]
    if not isinstance(traces, list) or not all(isinstance(trace, dict) for trace in traces):
        raise ValueError("invalid trace table")
    for event in events:
        for row in event["observations"]:
            if "rtl_trace_index" not in row and "rtl_trace" not in row:
                continue  # Historical observations may have no source trace.
            index = row.pop("rtl_trace_index")
            if type(index) is not int or not 0 <= index < len(traces) or "rtl_trace" in row:
                raise ValueError("invalid historical trace reference")
            row["rtl_trace"] = traces[index]
    return events


def review_snapshot(run: Path, stage: str, summary: Path, summary_digest: str) -> dict:
    """Bind decisions to both result bytes and its exact sealed input inventory."""
    technical = EvidenceStore(run).inspect_one(stage)
    files = (summary, technical.record, technical.record.with_suffix(".sha256"))
    snapshot = EvidenceStore(run).fingerprint({p.relative_to(run).as_posix(): p for p in files})
    if (technical.integrity != "VERIFIED" or technical.freshness != "CLEAN"
            or technical.outputs.get(summary.relative_to(run).as_posix()) != snapshot[summary.relative_to(run).as_posix()]
            or technical.record.with_suffix(".sha256").read_text().strip() != snapshot[technical.record.relative_to(run).as_posix()]
            or summary_digest != snapshot[summary.relative_to(run).as_posix()]):
        raise ValueError("technical result changed during review inspection")
    return snapshot


def inspect_reviews(run: Path, stage: str, result: dict, summary_digest: str | None) -> dict:
    """Read the independent sealed ledger, never rewriting technical evidence."""
    folder = run / stage
    path = folder / "reviews.json"
    key = path.relative_to(run).as_posix()
    entry = EvidenceStore(run).inspect_one(stage + "/reviews")
    events = []
    ledger_state = "MISSING"
    if entry.state != "MISSING" or path.exists() or path.is_symlink():
        ledger_state = "CORRUPT"
        if (entry.integrity == "VERIFIED" and key in entry.outputs and key not in entry.changes
                and not any(p.is_symlink() for p in (path, *path.parents) if p == run or run in p.parents)):
            try:
                ledger = json.loads(path.read_text(encoding="utf-8"))
                decoded = unpack_ledger(ledger)
                for event in decoded:
                    if (event["decision"] not in {"accept", "revoke"} or not isinstance(event["snapshot"], dict)
                            or not isinstance(event["targets"], list) or not all(isinstance(t, str) for t in event["targets"])
                            or not isinstance(event["observations"], list)
                            or [row["key"] for row in event["observations"]] != event["targets"]
                            or not all(isinstance(row.get("rtl_trace", {}), dict) for row in event["observations"])
                            or not all(isinstance(event[k], str) and event[k].strip()
                                       for k in ("reason", "reviewer", "reference", "timestamp"))):
                        raise ValueError("invalid review event")
                events = decoded
                ledger_state = "VERIFIED"
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
    usable = (result["freshness"] == "CLEAN" and result["integrity"] == "VERIFIED"
              and result["technical_status"] != "NOT_RUN" and bool(result["details"]))
    snapshot = review_snapshot(run, stage, result["summary"], summary_digest) if usable else {}
    accepted = {}
    if usable and ledger_state == "VERIFIED" and entry.freshness == "CLEAN" and entry.inputs == snapshot:
        # Do not silently restore decisions from an older review generation.
        active = []
        for event in reversed(events):
            if event["snapshot"] != snapshot:
                break
            active.append(event)
        for event in reversed(active):
            for target in event["targets"]:
                if event["decision"] == "accept":
                    accepted[target] = event
                else:
                    accepted.pop(target, None)
    elif ledger_state == "VERIFIED":
        ledger_state = "STALE"
    targets = review_targets(result["details"])
    counts = {}
    for dimension in DIMENSIONS:
        counts[dimension] = {"OPEN": 0, "PASS_REVIEWED": 0, "FAIL": 0}
    for target in targets:
        decision = accepted.get(target["key"])
        target["status"] = ("FAIL" if target["blocked"] else "PASS_REVIEWED" if decision else "OPEN")
        if decision and not target["blocked"]:
            target["decision"] = {k: decision[k] for k in ("reviewer", "reason", "reference", "timestamp")}
        counts[target["dimension"]][target["status"]] += 1
    states = {d: ("STALE" if result["freshness"] == "STALE" else "NOT_RUN" if not usable
                  else "INVALID" if ledger_state == "CORRUPT" else "FAIL" if c["FAIL"] else "OPEN" if c["OPEN"]
                  else "PASS_REVIEWED" if c["PASS_REVIEWED"] else "PASS") for d, c in counts.items()}
    status = ("STALE" if result["freshness"] == "STALE" else "NOT_RUN" if not usable else "FAIL" if result["technical_status"] == "FAIL" or "FAIL" in states.values()
              else "INVALID" if ledger_state == "CORRUPT" else "OPEN" if "OPEN" in states.values()
              else "PASS_REVIEWED" if "PASS_REVIEWED" in states.values() else "PASS")
    return {"status": status, "ledger_state": ledger_state, "path": str(path), "snapshot": snapshot,
            "counts": counts, "dimensions": states, "targets": targets, "history": events}


def update_reviews(request, graph, stage: str, inspect) -> dict:
    """Record one explicit decision under a lock, preserving previous decisions."""
    if request.action not in {"accept", "revoke"}:
        raise ValueError("unsupported review decision")
    if not isinstance(request.message, str) or not request.message.strip():
        raise ValueError("review decision requires a non-empty message (reason)")
    reviewer = request.reviewer.strip() or getpass.getuser()
    reference = request.reference.strip() or "No external reference supplied"
    if not reviewer.strip():
        raise ValueError("reviewer identity unavailable; supply --reviewer")
    dimension, separator, target = (request.selector or "").partition(":")
    if not separator:
        target, dimension = dimension, "all"
    if dimension not in (*DIMENSIONS, "all") or not target:
        raise ValueError("select a review target, optionally prefixed by its dimension")
    result = inspect()
    if not result["review"]["snapshot"]:
        raise ValueError("review requires CLEAN, VERIFIED technical results; run analysis explicitly")
    run = graph.run_dir
    folder = run / stage
    if any(p.is_symlink() for p in (folder, *folder.parents) if p == run or run in p.parents):
        raise ValueError("unsafe review folder")
    fd = os.open(folder / ".reviews.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = inspect()
        review = result["review"]
        if not review["snapshot"] or review["ledger_state"] == "CORRUPT":
            raise ValueError("review requires clean technical results and an intact ledger")
        wanted = "OPEN" if request.action == "accept" else "PASS_REVIEWED"
        selected = [t for t in review["targets"] if t["status"] == wanted
                    and (dimension == "all" or t["dimension"] == dimension)
                    and (target == "all" or target in {t["id"], t["check"], t["finding_id"]})]
        if not selected:
            raise ValueError("no eligible review targets; technical FAIL cannot be accepted")
        event = {"decision": request.action, "targets": [t["key"] for t in selected],
                 "observations": selected, "snapshot": review["snapshot"],
                 "reason": request.message.strip(), "reviewer": reviewer,
                 "reference": reference, "timestamp": datetime.now(timezone.utc).isoformat()}
        path = folder / "reviews.json"
        evidence = EvidenceStore(run)
        summary_digest = review["snapshot"][result["summary"].relative_to(run).as_posix()]
        if review_snapshot(run, stage, result["summary"], summary_digest) != review["snapshot"]:
            raise ValueError("technical result changed during review")
        evidence.write(path, (json.dumps(pack_ledger([*review["history"], event]),
                                         separators=(",", ":"), sort_keys=True) + "\n").encode())
        EvidenceStore(run).publish("record", stage + "/reviews", {name: run / name for name in review["snapshot"]}, {path.relative_to(run).as_posix(): path})
        return inspect()
