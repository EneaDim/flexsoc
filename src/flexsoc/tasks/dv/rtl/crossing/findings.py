"""Construct canonical crossing findings and source provenance."""
from collections import Counter, defaultdict
from functools import lru_cache
from .design import Design, Register, SourceLocation

def event_logic_findings(design: Design, config: dict, *, reset: bool = False) -> list[dict]:
    """Describe combinational event paths with their observed fan-in and receiver inventory.

    Mux and gate describe syntax, not safe clock switching or isolation. Latch
    transparency and glitch freedom cannot be established by this traversal.
    """
    groups = {}
    declared = {d.get("reset" if reset else "clock") for d in config.get("clock_domains", ())}
    for reg in design.registers.values():
        signal = reg.reset if reset else reg.clock
        edge = reg.reset_edge if reset else reg.edge
        key = (signal, edge)
        if key in groups:
            groups[key]["receivers"].append(reg.name)
            groups[key]["receiver_locations"].append({"name": reg.name, "file": reg.file, "line": reg.line})
            continue
        if not signal or not design.has_combination(signal):
            continue
        # Follow the combinational cone until its sequential/input frontiers.
        pending, seen, shapes = [signal], set(), set()
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            seen.add(node)
            if node in design.event_logic:
                shapes.add(design.event_logic[node])
            if node not in design.registers and node not in design.inputs:
                pending.extend(design.links.get(node, ()))
        drivers, inputs = design.frontier({(signal, None)})
        boundary = {design.inputs[e] for e in inputs}
        kind = "reset" if reset else "clock"
        item = finding("RDC-012" if reset else "CDC-013", "REVIEW",
                       f"Combinational {kind} driver; glitch freedom not established", destination=reg)
        item.update(event_signal=design.names.get(signal, signal), event_edge=edge,
                    logic_shapes=sorted(shapes) or ["OTHER_OR_OPAQUE"],
                    event_cone=sorted(design.names.get(node, design.inputs.get(node, node)) for node in seen),
                    declared_event_inputs=sorted(boundary & declared),
                    other_boundary_inputs=sorted(boundary - declared),
                    sequential_drivers=sorted(design.registers[e].name for e in drivers),
                    receivers=[], receiver_locations=[],
                    obligation=f"Establish glitch-free {kind} behavior for every permitted control transition and operating mode.")
        groups[key] = item
        groups[key]["receivers"].append(reg.name)
        groups[key]["receiver_locations"].append({"name": reg.name, "file": reg.file, "line": reg.line})
    return list(groups.values())


def finding(check: str, status: str, message: str, source: Register | None = None,
            destination: Register | None = None) -> dict:
    """Build a JSON finding with original endpoint locations when available."""
    result = {"check": check, "status": status, "message": message}
    for label, endpoint in (("source", source), ("destination", destination)):
        if endpoint is not None:
            result[label] = {"name": endpoint.name, "file": endpoint.file, "line": endpoint.line}
    return result


def analyze_result(checks: dict, limitations: set[str]) -> dict:
    """Report each check and never represent incomplete screening as PASS."""
    records = []
    for identifier, check in checks.items():
        name, findings = check[:2]
        coverage = check[2] if len(check) >= 3 else "NOT_RUN" if findings is None else "PARTIAL"
        local_scope = check[3] if len(check) == 4 else ""
        status = ("NOT_RUN" if findings is None else "FAIL" if any(f["status"] == "FAIL" for f in findings)
                  else "REVIEW" if any(f["status"] == "REVIEW" for f in findings) or (limitations and not local_scope) or coverage == "OBLIGATION_ONLY"
                  else "N/A" if coverage == "NOT_APPLICABLE" else "PASS")
        record = {"id": identifier, "name": name, "status": status,
                  "coverage": coverage, "finding_count": len(findings or []), "findings": findings or []}
        if local_scope:
            record["coverage_scope"] = local_scope
        records.append(record)
    status = ("FAIL" if any(r["status"] == "FAIL" for r in records) else
              "REVIEW" if limitations or any(r["coverage"] not in {"COMPLETE", "NOT_APPLICABLE"} or r["status"] in {"REVIEW", "NOT_RUN"}
                                             for r in records) else "PASS")
    return {"technical_status": status, "checks": records, "limitations": sorted(limitations)}


def add_source_trace(design: Design, result: dict, scope: str, crossings: list[tuple]) -> None:
    """Attach deterministic crossing IDs and original RTL references to every finding.

    Crossing witnesses use the extracted dependency graph. Other findings get
    associated endpoint, control, domain or configuration references, never
    a fabricated source range. Grouped findings may reference several crossings.
    """
    names = defaultdict(set)
    for ident, name in (*design.names.items(), *design.inputs.items(), *design.boundary_names.items()):
        names[name].add(ident)
    for ident, reg in design.registers.items():
        names[reg.name].add(ident)
    pairs = defaultdict(list)
    position_pairs = defaultdict(list)
    domain_pairs = defaultdict(list)
    ordered = sorted(crossings, key=lambda entry: (design.registers[entry[1]].name,
                     design.registers[entry[2]].name, design.registers[entry[1]].line,
                     design.registers[entry[2]].line, entry[1].split("@")[-1] if "@" in entry[1] else "",
                     entry[2].split("@")[-1] if "@" in entry[2] else ""))
    primary = {}
    gray_pairs = {(f["source"]["name"], f["destination"]["name"])
                  for check in result["checks"] if check["id"] == "CDC-015" for f in check["findings"]}
    prelogic = {(f["source"]["name"], f["destination"]["name"])
                for check in result["checks"] if check["id"] == "CDC-012" for f in check["findings"]}
    for index, (item, source, destination) in enumerate(ordered, 1):
        identifier = f"{scope.upper()}-X{index:03d}"
        item["crossing_id"] = identifier
        item["assessment_coverage"] = "OBSERVED_PATH_ONLY"
        item["obligation_status"] = "CORRECTION_REQUIRED" if item["assessment"] == "FAIL" else "OPEN"
        pair = (item["source"]["name"], item["destination"]["name"])
        pairs[pair].append(identifier)
        position_pairs[(pair, item["source"]["file"], item["source"]["line"],
                        item["destination"]["file"], item["destination"]["line"])].append(identifier)
        domain_pairs[(tuple(item["source_domain"]), tuple(item["destination_domain"]))].append(identifier)
        primary[identifier] = (item, source, destination)
        if item["assessment"] == "REVIEW":
            protection = item.get("protection")
            item["review_reason"] = ("COORDINATED_RESET_CONTRACT" if scope == "rdc" and item.get("reset_relationship") == "COORDINATED_EPOCH" else
                                     "RESET_ISOLATION_OR_SEQUENCE" if scope == "rdc" and protection != "NOT_ESTABLISHED" else
                                     "PRE_SYNCHRONIZER_LOGIC" if scope == "cdc" and (protection == "PRELOGIC_CHAIN" or protection == "NOT_ESTABLISHED" and pair in prelogic) else
                                     "PROTECTION_NOT_ESTABLISHED" if protection == "NOT_ESTABLISHED" else
                                     "FIFO_PROTOCOL" if protection in {"FIFO_POINTER_CANDIDATE", "FIFO_STORAGE_CANDIDATE"} else
                                     "HANDSHAKE_PROTOCOL" if protection == "BUNDLED_DATA_CANDIDATE" else
                                     "GRAY_TRANSITIONS" if pair in gray_pairs else
                                     "CLOCK_TIMING_INTENT" if protection == "TIMED_PATH" else
                                     "RESET_COMPATIBILITY" if protection in {"RESET_MISMATCH", "RESET_UNRESOLVED"} else
                                     "PROTOCOL_OBLIGATION")
    # Compute each receiving cone once, keeping the same first witnesses.
    receivers = defaultdict(set)
    for _, source, destination in primary.values():
        receivers[destination].add(source)
    witnesses = {(source, destination): path
                 for destination, sources in receivers.items()
                 for source, path in design.dependency_paths(sources, destination).items()}
    consumers = {}
    inventory_references = {}
    # Reuse coordinates and per-signal source inventories during this analysis.
    # These are read-only facts from the completed Design, not persistent caches.
    location_cache = {}
    signal_locations = {}
    sort_keys = {}
    event_references = {}

    def add_locations(ident):
        if ident not in signal_locations:
            reg = design.registers.get(ident)
            name = reg.name if reg else design.names.get(ident, design.inputs.get(ident, ident))
            locations = design.source_locations.get(ident, set())
            if not locations and reg and reg.file and reg.line > 0:
                locations = {SourceLocation(reg.file, reg.line, None, None, None, "process_start")}
            entries = {}
            for loc in locations:
                key = (name, loc)
                if key not in location_cache:
                    ref = loc.as_dict(name)
                    location_cache[key] = ref
                    sort_keys[id(ref)] = (ref["file"], ref["line"], ref["signal"], ref["role"],
                                          ref["end_line"] or 0, ref["column"] or 0, ref["end_column"] or 0)
                entries[key] = location_cache[key]
            signal_locations[ident] = (name, entries)
        return signal_locations[ident]

    def events_for(ident):
        if ident not in event_references:
            reg = design.registers.get(ident)
            events = set()
            if reg:
                for event in (reg.clock, reg.reset, reg.synchronous_reset):
                    if event:
                        events.add(event)
                        root, _, _ = design.event_root(event)
                        if root:
                            events.add(root)
            event_references[ident] = events
        return event_references[ident]

    @lru_cache(maxsize=32)
    def locations_for(identifiers):
        """Reuse identical observed cones; keep the exact original ordering."""
        unique, missing = {}, set()
        for ident in sorted(identifiers, key=lambda key: (design.names.get(key, ""), key)):
            name, entries = add_locations(ident)
            if not entries:
                missing.add(name)
            unique.update(entries)
        return sorted(unique.values(), key=lambda ref: sort_keys[id(ref)]), sorted(missing)

    for check in result["checks"]:
        if check["status"] == "REVIEW":
            check["review_reason"] = ("COVERAGE_ONLY" if not check["findings"] else
                                      "OBLIGATION" if check["coverage"] == "OBLIGATION_ONLY" else "FINDINGS")
        for index, item in enumerate(check["findings"], 1):
            item["finding_id"] = f"{check['id']}-F{index:03d}"
            # Exact structured names only: never parse arbitrary message text.
            referenced = set()
            pending = [item]
            while pending:
                value = pending.pop()
                if isinstance(value, dict):
                    if {"name", "file", "line"} <= value.keys():
                        # Repeated elaborated writers can share a signal name.
                        candidates = names.get(value["name"], ())
                        matched = {key for key in candidates if key in design.registers
                                   and (design.registers[key].file, design.registers[key].line) == (value["file"], value["line"])}
                        referenced.update(matched or candidates)
                    else:
                        for key, entry in value.items():
                            if key in {"finding_id", "message", "obligation", "assessment_reason", "assessment_obligation", "file"}:
                                continue
                            if key in {"control_registers", "control_inputs"} and isinstance(entry, list):
                                # RDC isolation findings share receiving control inventories.
                                if id(entry) not in inventory_references:
                                    inventory_references[id(entry)] = {ident for name in entry for ident in names.get(name, ())}
                                referenced.update(inventory_references[id(entry)])
                            else:
                                pending.append(entry)
                elif isinstance(value, (tuple, list)):
                    pending.extend(value)
                elif isinstance(value, str):
                    referenced.update(names.get(value, ()))
            source_name = item.get("source", {}).get("name", "")
            destination_name = item.get("destination", {}).get("name", "")
            src, dst = item.get("source", {}), item.get("destination", {})
            linked = set(position_pairs.get(((source_name, destination_name), src.get("file"), src.get("line"),
                                             dst.get("file"), dst.get("line")), ()))
            for dst in item.get("destinations", ()):
                linked.update(pairs.get((source_name, dst), ()))
            for src in item.get("sources", ()):
                linked.update(pairs.get((src, destination_name), ()))
            if check["id"] == "CDC-002":
                clocks = set(item.get("clocks", ()))
                for (a, b), identifiers in domain_pairs.items():
                    if clocks == {a[0], b[0]}:
                        linked.update(identifiers)
            if check["id"] == "RDC-014":
                linked.update(identifier for identifier in domain_pairs.get((tuple(item["source_domain"]), tuple(item["destination_domain"])), ())
                              if primary[identifier][0].get("destination_resetless") == item["destination_resetless"])
            if check["id"] == "CDC-016":
                for chain in (item.get("forward_chain", ()), item.get("reverse_chain", ())):
                    if len(chain) >= 2:
                        linked.update(pairs.get(tuple(chain[:2]), ()))
                for storage in item.get("storage", ()):
                    linked.update(pairs.get((storage["writer"], storage["reader"]), ()))
            if check["id"] == "CDC-007":
                linked.update(identifier for (_, dst), ids in pairs.items() if dst == source_name for identifier in ids)
            if item.get("crossing_id"):
                linked = {item["crossing_id"]}
            if linked:
                item["crossing_ids"] = sorted(linked)
            path = []
            protection_paths = []
            if item.get("crossing_id"):
                _, source, destination = primary[item["crossing_id"]]
                path = witnesses[source, destination]
                referenced.update(path)
                referenced.update((source, destination))
                # Include observed direct receiving stages as protection evidence.
                if scope == "cdc" and item.get("protection") in {"DIRECT_CHAIN", "RESET_MISMATCH", "RESET_UNRESOLVED", "FIFO_POINTER_CANDIDATE", "FIFO_POINTER_CHAIN", "PRELOGIC_CHAIN"}:
                    if destination not in consumers:
                        consumers[destination] = sorted(design.consumers(destination), key=lambda key: design.registers[key].name)
                    for consumer in consumers[destination]:
                        if design.trace_alias(design.registers[consumer].direct_data) == (destination, False):
                            referenced.add(consumer)
                            pair = (destination, consumer)
                            if pair not in witnesses:
                                witnesses[pair] = design.dependency_path(*pair)
                            witness = witnesses[pair]
                            referenced.update(witness)
                            if witness:
                                protection_paths.append(witness)
            # Include event drivers and the exact same source coordinates.
            for ident in tuple(referenced):
                referenced.update(events_for(ident))
            refs, missing = locations_for(frozenset(referenced))
            item["rtl_trace"] = {"kind": "OBSERVED_DEPENDENCY_WITNESS" if path else "ASSOCIATED_LOCATIONS" if refs else "UNAVAILABLE",
                                 "path": [design.registers[key].name if key in design.registers else design.names.get(key, design.inputs.get(key, key)) for key in path],
                                 "protection_paths": [[design.registers[key].name if key in design.registers else design.names.get(key, design.inputs.get(key, key)) for key in chain] for chain in protection_paths],
                                 "locations": refs,
                                 "unlocated_signals": missing,
                                 "note": "Conservative dependency witness and associated source statements; not a complete sensitized path" if path else
                                         "Associated source positions, not an ordered dependency path" if refs else
                                         "No source position established; inspect the configuration or unresolved analysis context"}
            if check["id"] in {"CDC-002", "CDC-018", "RDC-018", "RDC-014"} or item.get("reset_relationship") == "COORDINATED_EPOCH":
                item["rtl_trace"]["configuration_reference"] = ".fx/settings.json"
    related_checks = defaultdict(set)
    for check in result["checks"]:
        for item in check["findings"]:
            for identifier in item.get("crossing_ids", ()):
                related_checks[identifier].add(check["id"])
    for identifier, (item, _, _) in primary.items():
        item["related_checks"] = sorted(related_checks[identifier])
    result["review_counts"] = dict(sorted(Counter(item["review_reason"] for item, _, _ in crossings
                                                if "review_reason" in item).items()))
    result["obligation_counts"] = dict(sorted(Counter(item["obligation_status"] for item, _, _ in crossings).items()))
    # Distinguish lack of a finding from a completed check. The legacy rule
    # status remains conservative; neither a coverage-only REVIEW nor an open
    # obligation is represented as an RTL violation.
    for check in result["checks"]:
        observations = [item.get("assessment", item["status"]) for item in check["findings"]]
        check["observation_status"] = ("FAIL" if "FAIL" in observations else "REVIEW" if "REVIEW" in observations else
                                       "PASS" if observations else "NO_FINDING" if check.get("review_reason") == "COVERAGE_ONLY" else check["status"])
