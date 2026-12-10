"""Per-workspace operational preferences; never part of hardware Evidence."""
from __future__ import annotations

import os
from pathlib import Path

import click
from click.core import ParameterSource

from flexsoc.tasks.config.context import Workspace, RuntimeSettings

# Shared options have identical semantics wherever accepted. All other value
# options are stage-local. Actions, destructive flags and authored metadata
# are deliberately not remembered.
SHARED = {"itf", "lang", "project_root", "level"}
SCOPED = {"test", "seed", "timeout", "period_ns", "coverage", "viewer", "tool",
          "priority", "owner", "scope", "kind", "uncovered", "library",
          "display_backend", "wave_format", "wave_view", "wave_layout"}
FILTERS = {"itf", "test", "tool", "priority", "owner", "scope", "kind", "uncovered"}


def workspace(ctx: click.Context) -> Path | None:
    """Resolve an existing configured run without selecting or creating it."""
    try:
        path = Workspace(ctx.params.get("ws")).root
    except FileNotFoundError:
        return None
    except ValueError as exc:
        raise click.UsageError(str(exc)) from exc
    settings = path / ".flexsoc/settings.json"
    return path if settings.is_file() and not settings.is_symlink() else None


def applicable(stage: str, name: str, p: dict) -> bool:
    """Keep inherited values out of operations for which they are not valid."""
    if stage == "soc":
        if name == "itf":
            return bool(p.get("setup"))
        if name == "library":
            return bool(p.get("import_releases"))
        if name == "project_root":
            return bool(p.get("import_releases") or p.get("produce"))
    if name == "library":
        return bool(p.get("save"))
    if name == "lang":
        return bool(p.get("setup"))
    if name == "itf":
        if stage == "rtl":
            return bool(p.get("top"))
        if stage == "rtest":
            return not any(p.get(k) for k in ("interfaces", "setup", "validate", "list_tests"))
    if stage == "mtest" and name in {"tool", "timeout"}:
        return bool(p.get("execute"))
    if stage == "rtest":
        if name == "test":
            return not any(p.get(k) for k in ("setup", "validate", "list_tests", "clean", "interfaces"))
        if name in {"coverage", "seed", "timeout"}:
            return bool(p.get("simulate"))
        if name in {"viewer", "display_backend", "wave_format", "wave_view", "wave_layout"}:
            return bool(p.get("wave"))
    if name == "period_ns":
        return bool(p.get("setup"))
    if stage == "coverage" and name in {"scope", "kind", "uncovered"}:
        return bool(p.get("debug"))
    if stage == "lint" and name in {"priority", "owner"}:
        return not p.get("run_analysis")
    return True


def invoke_with_settings(command, ctx: click.Context, invoke):
    """Resolve typed Click values centrally and remember only explicit valid overrides."""
    p = ctx.params
    stage = ctx.info_name.split()[-1] if ctx.info_name else command.name
    if stage == "catalog":
        stage = "lint_catalog"
    isolated = p.pop("isolated", False) or os.environ.get("FLEXSOC_ISOLATED") == "1"
    all_values = p.pop("all_values", False)
    rich = p.pop("rich_output", False)
    plain_output = p.pop("plain_output", False)
    if all_values and any(p.get(k) for k in ("simulate", "run", "produce", "run_analysis", "run_flag", "clean", "wave", "setup", "validate", "save", "load", "compact", "top", "fetch", "initialize", "force")):
        raise click.UsageError("--all is a result-view/report filter override")
    explicit = {name for name in p if ctx.get_parameter_source(name) == ParameterSource.COMMANDLINE}
    formats = [name for name, enabled in (("json", p.get("as_json")), ("plain", p.get("plain") or plain_output), ("rich", rich)) if enabled]
    if len(formats) > 1:
        raise click.UsageError("select one of --json, --plain, --rich")
    # Initialization/load/select explicitly choose a new workspace and cannot
    # inherit options from the previously selected one.
    release_transfer = stage == "package" and any(p.get(key) is not None for key in ("load", "compact"))
    switch = (stage == "config" and (p.get("initialize") or p.get("select") is not None)) or release_transfer
    selected = None if switch else workspace(ctx)
    run = None if isolated else selected
    # Explicit preference management is owned by ConfigTask, including errors.
    managing = stage == "config" and (p.get("reset_options") or p.get("unset_option") is not None
                                     or p.get("options") or any(p.get(k) is not None for k in SHARED))
    try:
        # Management actions inherit presentation, but never operational selectors.
        saved = RuntimeSettings(run).read()
    except (OSError, ValueError) as exc:
        raise click.UsageError(str(exc)) from exc
    if selected is not None and "ws" in p and p["ws"] is None:
        p["ws"] = selected
    changes: dict[str, dict] = {}
    for param in sorted(command.params, key=lambda param: param.name != "level"):
        name = param.name
        if name not in p or name not in SHARED | SCOPED:
            continue
        if stage == "config" or release_transfer:
            continue
        # L1 Trace is common. An explicit interface is still checked by its CLI.
        if stage == "trace" and name == "itf" and p.get("level") == "L1" and name not in explicit:
            continue
        scope = "shared" if name in SHARED else stage
        if name in explicit:
            value = p[name]
            if isinstance(value, Path):
                value = str(value.expanduser().resolve())
            if value is not None:
                changes.setdefault(scope, {})[name] = value
        elif applicable(stage, name, p) and not (all_values and name in FILTERS):
            value = saved.get(scope, {}).get(name)
            if value is not None:
                try:
                    p[name] = param.type_cast_value(ctx, value)
                except click.BadParameter as exc:
                    raise click.UsageError(f"saved {scope}.{name}={value!r} is not valid for {stage}; "
                                           f"pass --{name.replace('_', '-')} explicitly or unset the preference") from exc
    if formats:
        changes["output"] = {"format": formats[0]}
    mode = formats[0] if formats else saved.get("output", {}).get("format", "rich")
    if mode == "json" and "as_json" in p and not ((p.get("wave") and not p.get("prepare_only")) or p.get("open_report")):
        p["as_json"] = True
    if mode == "plain" and "plain" in p:
        p["plain"] = True
    if rich:
        if "as_json" in p:
            p["as_json"] = False
        if "plain" in p:
            p["plain"] = False
    if mode == "plain":
        ctx.color = False

    def persist():
        """Remember successful selection changes without touching hardware settings."""
        if isolated:
            return
        if managing or (stage == "config" and p.get("select") is not None) or release_transfer:
            return
        actual = run or workspace(ctx)
        if actual is None:
            return
        if changes:
            def merge(data):
                """Update only the keys explicitly provided by this invocation."""
                for scope, values in changes.items():
                    data.setdefault(scope, {}).update(values)
            try:
                RuntimeSettings(actual).update(merge)
            except (OSError, ValueError) as exc:
                raise click.ClickException(str(exc)) from exc

    from flexsoc.executors.process import ExecutionMetrics
    from flexsoc.interfaces.cli.output import format_bytes, output_mode, progress_mode, render_completion
    import sys
    # Operational telemetry is separate from stage Evidence. Only actual tool
    # invocations from producer actions get a persisted command measurement.
    producing = stage not in {"doctor", "config"} and any(p.get(key) for key in (
        "simulate", "execute", "produce", "run", "run_analysis", "run_flag", "top", "rtl", "sw", "doc",
        "export", "python_driver", "validate", "fetch", "wave"))
    measurement_run = workspace(ctx) if producing else None
    # Preserve the existing measurement publication contract. Internal actions
    # may display elapsed time without creating operational files.
    show_completion = producing or any(p.get(key) for key in (
        "setup", "initialize", "select", "save", "load", "compact", "validate", "report", "clean",
        "reset_options", "unset_option")) or (stage == "config" and
                                                any(p.get(key) for key in ("name", "version")))
    context = " / ".join(str(value) for value in (stage, p.get("itf"), p.get("test"))
                         if value is not None)
    measurement = ExecutionMetrics(measurement_run)
    status = 0
    with output_mode(mode), progress_mode("silent" if p.get("as_json") or mode == "json" else mode, context) as observed:
        try:
            try:
                result = invoke(ctx)
            except click.exceptions.Exit:
                # A producer may return an actual FAIL after accepting valid options.
                persist()
                raise
            except BaseException as exc:
                if observed and isinstance(exc, click.ClickException) and not isinstance(exc, click.UsageError):
                    persist()
                raise
            else:
                if isinstance(result, int):
                    status = result
                persist()
                return result
        except BaseException as exc:
            # Include persistence failures, not an unrelated active exception in
            # a caller's enclosing exception handler.
            status = getattr(exc, "exit_code", 1)
            raise
        finally:
            metrics = None
            path = None
            elapsed = measurement.elapsed
            if producing and observed and measurement_run is not None:
                try:
                    metrics, path = measurement.publish(stage, status, elapsed, observed)
                except (OSError, ValueError) as exc:
                    # Telemetry failure must not mask a real tool failure.
                    click.echo(f"Could not record execution metrics: {exc}", err=True)
            if not p.get("as_json") and mode != "json" and (show_completion or observed):
                rows = [("Elapsed", f"{elapsed:.3f} s"), ("Exit code", status)]
                paths = []
                if metrics is not None:
                    rows.extend([("Artifacts written", format_bytes(metrics["written_bytes"])),
                                 ("Build files written", format_bytes(metrics["build_written_bytes"]))])
                if observed:
                    rows.append(("External calls", len(observed)))
                if path is not None:
                    paths.append(("Workspace", measurement_run))
                    paths.append(("Metrics", path.relative_to(measurement_run)))
                if status != 0:
                    from flexsoc.executors.command_log import active_log
                    log = active_log()
                    if log is not None:
                        paths.append(("Command log", log))
                    # Batch outcomes are reported by their owning task, not inferred from raw exit codes.
                    failed = [event for event in observed if "batch" not in event and event["returncode"] != 0]
                    if failed:
                        event = failed[-1]
                        code = event["returncode"]
                        rows.append(("Tool status (raw exit)", f"{Path(event['argv'][0]).name}: "
                                     + ("interrupted/error" if code is None else f"exit={code}")))
                click.echo(render_completion(stage, status == 0, rows, paths=paths,
                                             stream=sys.stderr), err=True)
