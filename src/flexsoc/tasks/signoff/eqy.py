"""Native EQY equivalence using the exact synthesized specialization."""
from pathlib import Path

from flexsoc.tasks.syn.common import native
from flexsoc.tasks.core.pdk.views import Technology, executable
from flexsoc.templates.engine import templates


def run_eqy(work: Path, top: str, stage: str, rtl_listing: Path, gold: Path,
                    gate: Path, technology: Technology, parameters: dict,
                    multiclock: bool, depth: int) -> dict:
    """Prove RTL-to-mapped or mapped-to-routed equivalence with concrete cell models."""
    config = work / "eqy.eqy"
    config.write_text(templates.render("signoff/eqy/eqy.eqy.j2", stage=stage,
        rtl_listing=rtl_listing, gold=gold, gate=gate, top=top, parameters=parameters,
        cell_models=tuple(map(str, technology.cell_models)), liberty=technology.liberty,
        multiclock=multiclock, depth=depth), encoding="utf-8")
    result = work / "eqy"
    try:
        native([executable("eqy"), "-j", "1", "-d", result, config], work, work / "eqy.log")
    except RuntimeError as exc:
        # A failed invocation or unproved partition is not a demonstrated mismatch.
        statuses = {}
        for path in sorted(result.glob("strategies/*/*/status")):
            tokens = path.read_text(encoding="utf-8", errors="replace").split()
            if tokens:
                statuses[str(path.parent.relative_to(result))] = tokens[0]
        markers = [name for name in ("FAIL", "UNKNOWN", "ERROR", "TIMEOUT")
                   if (result / name).is_file()]
        return {"status": "FAIL", "reason": str(exc), "proof_markers": markers,
                "partition_statuses": statuses}

    if not (result / "PASS").is_file():
        raise ValueError("EQY returned without its native PASS marker")
    partitions = tuple(sorted(path for path in (result / "strategies").iterdir() if path.is_dir()))
    if not partitions:
        raise ValueError("EQY produced no proof partitions")
    return {"status": "PASS", "partitions": len(partitions), "multiclock": multiclock,
            "proof_markers": ["PASS"], "scope": "RTL_TO_MAPPED" if stage == "post_syn" else "MAPPED_TO_IMPLEMENTED"}
