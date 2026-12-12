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
SHARED = {"itf", "lang", "project_root", "stage", "test"}
SCOPED = {"seed", "timeout", "period_ns", "coverage", "viewer", "tool",
          "priority", "owner", "scope", "kind", "uncovered", "library",
          "display_backend", "wave_format", "wave_view", "wave_layout", "waves", "target", "mode", "depth", "profiles",
          "activity", "duty", "path_limit", "require_complete", "tests", "exploration",
          "name", "provider", "revision", "ips", "host", "require_closed", "require_eligible"}
FILTERS = {"itf", "test", "tool", "priority", "owner", "scope", "kind", "uncovered", "target", "mode"}


def workspace(ctx: click.Context) -> Path | None:
    """Resolve an existing configured run without selecting or creating it."""
    try:
        path = Workspace(ctx.params.get("ws")).root
    except FileNotFoundError:
        return None
    except ValueError as exc:
        raise click.UsageError(str(exc)) from exc
    settings = Workspace(path).metadata / "settings.json"
    return path if settings.is_file() and not settings.is_symlink() else None


def applicable(stage: str, name: str, p: dict) -> bool:
    """Keep inherited values out of operations for which they are not valid."""
    if stage == "package" and name == "test":
        return bool(p.get("save")) and p.get("level") in ("L3", "L4")
    if stage == "ppa" and name in {"itf", "profiles", "activity", "duty", "path_limit", "require_complete"}:
        return bool(p.get("execute"))
    if stage in {"cdc", "rdc"} and name == "require_closed":
        return not any(p.get(key) for key in ("produce", "validate", "show", "debug", "docs", "accept", "revoke"))
    if stage == "formal":
        if name == "require_eligible":
            return not any(p.get(key) for key in ("setup", "validate", "run_flag"))
        if name in {"itf", "scope", "target", "mode"}:
            return not (p.get("setup") or p.get("validate"))
        if name in {"depth", "timeout"}:
            return bool(p.get("run_flag"))
    if stage == "pdk":
        if name == "name":
            return bool(p.get("setup") or p.get("fetch") or p.get("views") or p.get("revisions"))
        if name == "provider":
            return bool(p.get("fetch") or p.get("views") or p.get("revisions"))
        if name == "revision":
            return bool(p.get("fetch") or p.get("views"))
    if stage == "soc":
        if name in {"ips", "host"}:
            return bool(p.get("setup"))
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
        if name in {"coverage", "waves", "seed", "timeout"}:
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


def invoke_with_settings(command, ctx: click.Context, invoke, *, snapshot=False, only=None):
    """Resolve typed Click values centrally and remember only explicit valid overrides."""
    p = ctx.params
    stage = ctx.info_name.split()[-1] if ctx.info_name else command.name
    if stage == "catalog":
        stage = "lint_catalog"
    isolated = p.pop("isolated", False) or os.environ.get("FLEXSOC_ISOLATED") == "1"
    ctx.meta["flexsoc_isolated"] = isolated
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
    for param in command.params:
        name = param.name
        if name not in p or name not in SHARED | SCOPED or (only is not None and name not in only):
            continue
        if stage == "config" or release_transfer:
            continue
        # L1 Trace is common. An explicit interface is still checked by its CLI.
        if stage == "trace" and name == "itf" and p.get("level") == "L1" and name not in explicit:
            continue
        scope = "shared" if name in SHARED else stage
        if name in explicit:
            value = p[name]
            if stage == "pdk" and name == "name" and not applicable(stage, name, p):
                continue
            if isinstance(value, Path):
                value = str(value.expanduser().resolve())
            if value is not None:
                changes.setdefault(scope, {})[name] = value
        elif applicable(stage, name, p) and not (all_values and name in FILTERS):
            value = saved.get(scope, {}).get(name)
            if name == "test" and value is None:
                value = saved.get("rtest", {}).get("test")  # Pre-CLI-01 workspace.
            if stage == "report" and name == "tests" and value is None:
                test = saved.get("shared", {}).get("test")
                value = (test,) if test is not None else None
            if value is not None:
                try:
                    p[name] = param.type_cast_value(ctx, value)
                except click.BadParameter as exc:
                    raise click.UsageError(f"saved {scope}.{name}={value!r} is not valid for {stage}; "
                                           f"pass --{name.replace('_', '-')} explicitly or unset the preference") from exc
    # Mutually exclusive run-only flags form one shared preference, not two flags.
    if "new_attempt" in p and "reuse" in p:
        if p.get("new_attempt") and p.get("reuse"):
            raise click.UsageError("--new-attempt and --reuse are mutually exclusive")
        chosen = next((name for name in ("new_attempt", "reuse") if p.get(name)), None)
        if chosen and p.get("produce"):
            changes.setdefault("shared", {})["attempt_policy"] = chosen
        elif chosen is None and p.get("produce"):
            policy = saved.get("shared", {}).get("attempt_policy")
            if policy in ("new_attempt", "reuse"):
                p[policy] = True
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
                if "test" in changes.get("shared", {}) and "rtest" in data:
                    data["rtest"].pop("test", None)
                    if not data["rtest"]:
                        del data["rtest"]
            try:
                RuntimeSettings(actual).update(merge)
            except (OSError, ValueError) as exc:
                raise click.ClickException(str(exc)) from exc

    if snapshot:
        result = invoke(ctx)
        if stage == "ppa" or not result:
            persist()
        return result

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
    context = " / ".join(str(value) for value in (stage, p.get("stage"),
                         p.get("level") if stage in {"trace", "qualify", "package"} else None,
                         p.get("itf"), p.get("test")) if value is not None)
    measurement = ExecutionMetrics(measurement_run)
    status = 0
    action = next((key for key in ("setup", "validate", "initialize", "select", "produce", "run", "run_analysis",
                  "run_flag", "simulate", "execute", "fetch", "revisions", "views", "top", "rtl", "sw", "doc",
                  "export", "export_rdl", "python_driver", "wave", "save", "load", "compact", "show", "summary", "report", "clean") if p.get(key)), "execute")
    action = "run" if action in {"produce", "run_analysis", "run_flag", "simulate", "execute"} else action.replace("_", " ")
    with output_mode(mode), progress_mode("silent" if p.get("as_json") or mode == "json" else mode, context, action) as observed:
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
                    paths.append(("Metrics", path.resolve()))
                from flexsoc.executors.command_log import active_log
                log = active_log()
                # Root dispatch prints the failed command-log reference once.
                if log is not None and status == 0:
                    paths.append(("Command log", log))
                if status != 0:
                    # Batch outcomes are reported by their owning task, not inferred from raw exit codes.
                    failed = [event for event in observed if "batch" not in event and event["returncode"] != 0]
                    if failed:
                        event = failed[-1]
                        code = event["returncode"]
                        rows.append(("Tool status (raw exit)", f"{Path(event['argv'][0]).name}: "
                                     + ("interrupted/error" if code is None else f"exit={code}")))
                click.echo(render_completion(stage, status == 0, rows, paths=paths,
                                             stream=sys.stderr), err=True)
