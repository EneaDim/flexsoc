"""Inspect trace declarations and exact leaf-instance names, not power coverage."""
from pathlib import Path

from flexsoc.tasks.core.evidence.store import EvidenceStore
from flexsoc.tasks.signoff.power import instance_power


def trace_declarations(path: Path, scope: str, instances: set[str]) -> dict:
    """Count VCD header declarations under one exact recorded design scope.

    This is not a pin annotation parser. Aliases, bus widths and activity
    propagation prevent a one-to-one relationship with native OpenSTA counts.
    No waveform samples are read and no name translations are guessed.
    """
    prefix = scope.split("/")
    if not scope or not all(prefix):
        raise ValueError("invalid recorded activity scope")
    stack: list[str] = []
    codes: set[str] = set()
    matched: set[str] = set()
    descendant_scopes = root_vars = descendant_vars = leaf_vars = underscore_vars = scope_count = 0
    ended = False
    with path.open(encoding="utf-8", errors="strict") as stream:
        tokens = (token for line in stream for token in line.split())
        for directive in tokens:
            if not directive.startswith("$"):
                raise ValueError("invalid VCD declaration")
            args = []
            for token in tokens:
                if token == "$end":
                    break
                # Free-text comments and version strings are not needed.
                if directive in {"$scope", "$upscope", "$var", "$enddefinitions"}:
                    args.append(token)
            else:
                raise ValueError("unterminated VCD declaration")
            if directive == "$scope":
                if len(args) != 2:
                    raise ValueError("invalid VCD scope declaration")
                stack.append(args[1])
                if stack == prefix:
                    scope_count += 1
                elif stack[:len(prefix)] == prefix:
                    descendant_scopes += 1
            elif directive == "$upscope":
                if args or not stack:
                    raise ValueError("unbalanced VCD scope")
                stack.pop()
            elif directive == "$var":
                if len(args) < 4 or not args[1].isdigit() or int(args[1]) < 1:
                    raise ValueError("invalid VCD variable declaration")
                if stack[:len(prefix)] != prefix:
                    continue
                codes.add(args[2])
                if args[3].lstrip("\\").startswith("_"):
                    underscore_vars += 1
                if stack == prefix:
                    root_vars += 1
                else:
                    descendant_vars += 1
                    relative = "/".join(stack[len(prefix):])
                    if relative in instances:
                        matched.add(relative)
                        leaf_vars += 1
            elif directive == "$enddefinitions":
                if args or stack:
                    raise ValueError("unbalanced VCD declaration hierarchy")
                ended = True
                break
    if not ended or scope_count != 1:
        raise ValueError("VCD lacks a unique recorded activity scope")
    return {"scope": scope, "root_declarations": root_vars,
            "descendant_declarations": descendant_vars, "descendant_scopes": descendant_scopes,
            "unique_value_codes": len(codes), "underscore_declarations": underscore_vars,
            "reported_leaf_instances": len(instances),
            "underscore_leaf_instances": sum(name.rsplit("/", 1)[-1].lstrip("\\").startswith("_") for name in instances),
            "leaf_instances_with_declarations": len(matched), "leaf_declarations": leaf_vars,
            "unmatched_examples": sorted(instances - matched)[:8]}


def inspect_activity(root: Path, details: dict) -> dict:
    """Read the exact trace referenced by the recorded native power report."""
    if not details.get("report") or not details.get("instance_report"):
        return {}
    store = EvidenceStore(root)

    def recorded(value: str) -> Path:
        """Refuse external paths or symlinks in raw diagnostic references."""
        path = Path(value)
        name = path.relative_to(root).as_posix() if path.is_absolute() else path.as_posix()
        return store.checked_file(name)

    try:
        report = recorded(details["report"])
        values = {key: [] for key in ("activity_file", "activity_scope")}
        with report.open(encoding="utf-8") as stream:
            for line in stream:
                key, _, value = line.strip().partition("=")
                if key in values:
                    values[key].append(value)
        if any(len(entries) != 1 for entries in values.values()):
            raise ValueError("native report lacks unique activity file and scope")
        wave = recorded(values["activity_file"][0])
        if wave.suffix.lower() != ".vcd":
            raise ValueError("VCD header diagnostics require a VCD trace")
        cells = recorded(details["instance_report"])
        instances = set(instance_power(cells.read_text(encoding="utf-8")))
        return {"status": "OBSERVED", "wave": str(wave), "report": str(report),
                **trace_declarations(wave, values["activity_scope"][0], instances)}
    except (OSError, ValueError, TypeError) as exc:
        return {"status": "UNAVAILABLE", "reason": str(exc)}
