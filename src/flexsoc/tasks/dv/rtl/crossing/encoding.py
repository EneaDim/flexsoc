"""Lossless JSON encoding for technical results and engineering reviews.

The analysis and Python API retain their ordinary dictionaries. Only serialized
reports use shared references; historical inline reports need no migration.
"""
import json
import os
import tempfile
from pathlib import Path

ENCODING = "flexsoc.crossing.references.v1"
LOCATION_FIELDS = ("file", "line", "signal", "role", "end_line", "column", "end_column")
INVENTORIES = ("control_registers", "control_inputs")


def _rows(document):
    """Yield the explicit record containers, not arbitrary nested user data."""
    details = document.get("details", document)
    for check in details.get("checks", ()):
        yield check, "findings"
    review = document.get("review", {})
    if "targets" in review:
        yield review, "targets"
    for event in review.get("history", document.get("events", ())):
        yield event, "observations"


def _location_key(location):
    # Historical reviews can omit column/end-column metadata. Preserve the
    # exact original object, including absent versus explicitly null fields.
    return json.dumps(location, sort_keys=True, separators=(",", ":"))


def _runs(indices):
    """Encode consecutive indices as inclusive runs, preserving order and repeats."""
    start = end = None
    for index in indices:
        if end is not None and index == end + 1:
            end = index
            continue
        if start is not None:
            if end - start >= 2:
                yield (start, end)
            else:
                yield from range(start, end + 1)
        start = end = index
    if start is not None:
        if end - start >= 2:
            yield (start, end)
        else:
            yield from range(start, end + 1)


def pack_document(document: dict) -> dict:
    """Share coordinates, ordered location sets, traces and control inventories.

    Pool by value, memoizing object identities only during this call. Copy the
    small record containers, never mutate the original result or review ledger.
    """
    if "encoding" in document or "references" in document:
        raise ValueError("document already contains reference encoding")
    containers = list(_rows(document))
    traces_by_identity = {}
    locations_by_identity = {}
    unique_locations = {}
    for parent, key in containers:
        for row in parent[key]:
            trace = row.get("rtl_trace")
            if not isinstance(trace, dict) or id(trace) in traces_by_identity:
                continue
            traces_by_identity[id(trace)] = trace
            for location in trace.get("locations", ()):
                if id(location) not in locations_by_identity:
                    value = _location_key(location)
                    locations_by_identity[id(location)] = value
                    unique_locations.setdefault(value, location)
    # Global source order makes long shared cones cheap to encode as runs.
    def source_order(key):
        location = unique_locations[key]
        return (location.get("file", ""), location.get("line") or 0,
                location.get("signal", ""), location.get("role", ""),
                *(location.get(field) or 0 for field in LOCATION_FIELDS[4:]), key)

    keys = sorted(unique_locations, key=source_order)
    locations = [unique_locations[key] for key in keys]
    location_indices = {key: i for i, key in enumerate(keys)}
    by_identity = {ident: location_indices[key] for ident, key in locations_by_identity.items()}
    sets, set_indices, set_identity = [], {}, {}
    traces, trace_indices, trace_identity = [], {}, {}
    inventories, inventory_indices, inventory_identity = [], {}, {}

    def intern(value, table, indices, key):
        if key not in indices:
            indices[key] = len(table)
            table.append(value)
        return indices[key]

    def trace_ref(trace):
        identity = id(trace)
        if identity not in trace_identity:
            packed = dict(trace)
            if "locations" in trace:
                refs = trace["locations"]
                if id(refs) not in set_identity:
                    runs = tuple(_runs(by_identity[id(loc)] for loc in refs))
                    set_identity[id(refs)] = intern(runs, sets, set_indices, runs)
                packed["locations"] = set_identity[id(refs)]
            key = json.dumps(packed, sort_keys=True, separators=(",", ":"))
            trace_identity[identity] = intern(packed, traces, trace_indices, key)
        return trace_identity[identity]

    def pack_row(row):
        packed = dict(row)
        if "rtl_trace" in row:
            packed["rtl_trace"] = trace_ref(row["rtl_trace"])
        for field in INVENTORIES:
            if field in row:
                values = row[field]
                if id(values) not in inventory_identity:
                    inventory_identity[id(values)] = intern(values, inventories, inventory_indices, tuple(values))
                packed[field] = inventory_identity[id(values)]
        return packed

    def pack_details(details):
        if "checks" not in details:
            return dict(details)
        return {**details, "checks": [{**check, "findings": [pack_row(row) for row in check["findings"]]}
                                      for check in details["checks"]]}

    def pack_events(events):
        return [{**event, "observations": [pack_row(row) for row in event["observations"]]} for event in events]

    packed = pack_details(document)
    if "details" in document:
        packed["details"] = pack_details(document["details"])
    if "review" in document:
        review = document["review"]
        packed["review"] = dict(review)
        if "targets" in review:
            packed["review"]["targets"] = [pack_row(row) for row in review["targets"]]
        if "history" in review:
            packed["review"]["history"] = pack_events(review["history"])
    if "events" in document:
        packed["events"] = pack_events(document["events"])
    if traces or inventories:
        packed.update(encoding=ENCODING, references={"locations": locations, "location_sets": sets,
                                                     "traces": traces, "inventories": inventories})
    return packed


def unpack_document(document: dict) -> dict:
    """Decode an inline or reference-encoded document without copying shared cones."""
    if "encoding" not in document:
        if "references" in document:
            raise ValueError("missing crossing reference encoding")
        return document
    if document["encoding"] != ENCODING:
        raise ValueError("unsupported crossing reference encoding")
    tables = document["references"]
    if set(tables) != {"locations", "location_sets", "traces", "inventories"} or not all(isinstance(t, list) for t in tables.values()):
        raise ValueError("invalid crossing reference tables")
    locations = tables["locations"]
    if not all(isinstance(loc, dict) for loc in locations):
        raise ValueError("invalid crossing source coordinates")

    def lookup(table, index):
        if type(index) is not int or not 0 <= index < len(table):
            raise ValueError("invalid crossing reference")
        return table[index]

    sets = []
    for runs in tables["location_sets"]:
        refs = []
        for run in runs:
            if isinstance(run, (tuple, list)):
                if (len(run) != 2 or any(type(i) is not int for i in run)
                        or not 0 <= run[0] <= run[1] < len(locations)):
                    raise ValueError("invalid crossing location run")
                refs.extend(locations[run[0]:run[1] + 1])
            else:
                refs.append(lookup(locations, run))
        sets.append(refs)
    traces = []
    for trace in tables["traces"]:
        if not isinstance(trace, dict):
            raise ValueError("invalid crossing trace")
        traces.append({**trace, "locations": lookup(sets, trace["locations"])} if "locations" in trace else trace)
    inventories = tables["inventories"]
    if not all(isinstance(values, list) and all(isinstance(v, str) for v in values) for values in inventories):
        raise ValueError("invalid crossing control inventory")
    # The parsed document belongs to the reader; replacing references in place
    # avoids another large tree and keeps identical traces/sets shared.
    for parent, key in _rows(document):
        for row in parent[key]:
            if "rtl_trace" in row:
                row["rtl_trace"] = lookup(traces, row["rtl_trace"])
            for field in INVENTORIES:
                if field in row:
                    row[field] = lookup(inventories, row[field])
    del document["encoding"], document["references"]
    return document


def write_document(path: Path, document: dict) -> None:
    """Write the compact representation atomically, without a giant JSON string."""
    packed = pack_document(document)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".crossing-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(packed, stream, sort_keys=True, separators=(",", ":"))
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
