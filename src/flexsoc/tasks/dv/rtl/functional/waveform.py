"""Read and prepare recorded waveforms independently of simulation."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from flexsoc.executors.process import ExecutionContext
from flexsoc.executors.command_log import append_external

if TYPE_CHECKING:
    from flexsoc.tasks.dv.rtl.functional.tests import RTLTestsRequest


@dataclass(frozen=True)
class WaveSignal:
    """One variable declared by the real VCD hierarchy."""

    scope: tuple[str, ...]
    name: str
    width: int
    kind: str
    code: str
    bit_range: str = ""

    @property
    def path(self) -> str:
        """Return the full logical name used by Surfer."""
        return ".".join((*self.scope, self.name))

    @property
    def gtk_path(self) -> str:
        """Return the GTKWave name, including an explicit vector range."""
        return self.path + self.bit_range


class WaveformViewer:
    """Prepare verified, derived viewer files without running a simulation."""

    def __init__(self, request: RTLTestsRequest, top: str, config: dict,
                 ports: list[str], parameters: dict):
        """Capture the accepted metadata needed for waveform presentation."""
        self.request = request
        self.top = top
        self.config = config
        self.ports = ports
        self.parameters = parameters

    @staticmethod
    def digest(path: Path) -> str:
        """Hash the actual bytes of a regular file in bounded chunks."""
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"unsafe waveform file: {path}")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def inspect_vcd(path: Path) -> tuple[list[WaveSignal], dict]:
        """Read VCD declarations and temporal activity without loading samples in memory.

        This checks structural usability, not functional correctness or exact
        equivalence of every signal to the original FST.
        """
        signals: list[WaveSignal] = []
        scopes: list[str] = []
        scope_count = 0
        with path.open(encoding="utf-8", errors="strict") as stream:
            tokens = (token for line in stream for token in line.split())
            for command in tokens:
                if not command.startswith("$"):
                    raise ValueError(f"invalid VCD declaration: {command}")
                fields = []
                for token in tokens:
                    if token == "$end":
                        break
                    fields.append(token)
                else:
                    raise ValueError("unterminated VCD declaration")
                if command == "$scope":
                    if len(fields) != 2:
                        raise ValueError("invalid VCD scope")
                    scopes.append(fields[1])
                    scope_count += 1
                elif command == "$upscope":
                    if not scopes:
                        raise ValueError("unbalanced VCD scope")
                    scopes.pop()
                elif command == "$var":
                    if len(fields) < 4:
                        raise ValueError("invalid VCD variable")
                    kind, width, code, name = fields[:4]
                    if int(width) < 0 or (int(width) == 0 and kind != "string"):
                        raise ValueError("invalid VCD variable width")
                    suffix = "".join(fields[4:])
                    # Some writers attach the range to the reference token.
                    if not suffix and (match := re.fullmatch(r"(.+)(\[\d+:\d+\])", name)):
                        name, suffix = match.groups()
                    signals.append(WaveSignal(tuple(scopes), name, int(width), kind, code, suffix))
                elif command == "$enddefinitions":
                    if scopes:
                        raise ValueError("unbalanced VCD hierarchy")
                    break
            else:
                raise ValueError("VCD has no enddefinitions")
            if not signals or not scope_count:
                raise ValueError("waveform has no declared scopes or variables")
            codes = {signal.code for signal in signals}
            previous = {}
            timestamps = changes = 0
            tick = 0
            for token in tokens:
                if token.startswith("#"):
                    current = int(token[1:])
                    if current < tick:
                        raise ValueError("VCD timestamps are not monotonic")
                    tick = current
                    timestamps += 1
                    continue
                if token in {"$dumpvars", "$dumpall", "$dumpon", "$dumpoff", "$end"}:
                    continue
                if token.startswith("$"):
                    # Skip optional comments and other bounded directives.
                    for part in tokens:
                        if part == "$end":
                            break
                    else:
                        raise ValueError("unterminated VCD directive")
                    continue
                if token[0] in "01xXzZ":
                    value, code = token[0], token[1:]
                elif token[0] in "bBrRsS":
                    value, code = token, next(tokens, "")
                else:
                    raise ValueError(f"unsupported VCD value token: {token[:60]}")
                if code not in codes:
                    raise ValueError("VCD value references an undeclared variable")
                if tick > 0 and code in previous and previous[code] != value:
                    changes += 1
                previous[code] = value
        if not timestamps or tick <= 0 or not changes:
            raise ValueError("waveform contains no observed value changes over positive simulation time")
        return signals, {"scopes": scope_count, "variables": len(signals), "timestamps": timestamps,
                         "last_tick": tick, "value_changes": changes}

    @staticmethod
    def atomic_text(path: Path, text: str) -> None:
        """Publish a generated regular text file atomically, never follow a symlink."""
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"unsafe viewer artifact: {path}")
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            out.write(text)
        try:
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)

    def convert(self, wave: Path, directory: Path) -> tuple[Path, list[WaveSignal], dict]:
        """Use a real converter and hash-checked cache; publish only validated VCD."""
        vcd, manifest = directory / "wave.vcd", directory / "conversion.json"
        for path in (vcd, manifest):
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError(f"unsafe viewer cache: {path}")
        source_hash = self.digest(wave)
        start = time.monotonic()
        if vcd.is_file() and manifest.is_file():
            try:
                saved = json.loads(manifest.read_text(encoding="utf-8"))
                if (saved.get("source_sha256") == source_hash and
                        saved.get("vcd_sha256") == self.digest(vcd)):
                    signals, info = self.inspect_vcd(vcd)
                    return vcd, signals, dict(info, cache_hit=True, conversion_seconds=0.0,
                                              validation_seconds=time.monotonic() - start)
            except (ValueError, TypeError, AttributeError, OSError):
                # A damaged derivative may be recreated; the source is unchanged.
                pass
        executable = shutil.which("fst2vcd")
        if executable is None:
            raise FileNotFoundError("fst2vcd is required for waveform validation; install GTKWave (sudo apt install gtkwave)")
        argv = (executable, str(wave))
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=directory, suffix=".vcd", delete=False) as out:
                temp = Path(out.name)
                conversion_start = time.monotonic()
                try:
                    result = ExecutionContext.current().processes.run(argv, stdout=out, stderr=subprocess.PIPE, timeout=300)
                except subprocess.TimeoutExpired as exc:
                    raise RuntimeError("fst2vcd timed out after 300 seconds") from exc
                conversion_seconds = time.monotonic() - conversion_start
            log = result.stderr.decode("utf-8", errors="replace")
            self.atomic_text(directory / "conversion.log", log)
            append_external(argv, result.returncode, "", log)
            if result.returncode != 0:
                raise RuntimeError(f"fst2vcd failed (exit {result.returncode}); see {directory / 'conversion.log'}")
            validation_start = time.monotonic()
            signals, info = self.inspect_vcd(temp)
            if self.digest(wave) != source_hash:
                raise ValueError("original FST changed during waveform preparation")
            converted_hash = self.digest(temp)
            os.replace(temp, vcd)
            self.atomic_text(manifest, json.dumps({"source_sha256": source_hash,
                "vcd_sha256": converted_hash, "conversion_seconds": conversion_seconds, **info}, indent=2) + "\n")
            return vcd, signals, dict(info, cache_hit=False, conversion_seconds=conversion_seconds,
                                     validation_seconds=time.monotonic() - validation_start)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def groups(self, signals: list[WaveSignal], authored: dict | None = None
               ) -> tuple[list[tuple[str, list[WaveSignal]]], list[str]]:
        """Select signals by actual names, with metadata-derived functional groups."""
        mode = self.request.wave_view
        if authored is None and mode == "empty":
            return [], []
        if authored is None and mode == "all":
            groups: dict[str, list[WaveSignal]] = {}
            for signal in signals:
                groups.setdefault(".".join(signal.scope) or "Root", []).append(signal)
            return list(groups.items()), []
        # Verilator versions may add TOP or another prefix; locate the real
        # wrapper instance by name rather than constructing a guessed path.
        wrappers = {signal.scope for signal in signals if signal.scope and signal.scope[-1] == self.top + "_tb"}
        if not wrappers:
            # Some trace implementations omit the named wrapper level. Use
            # an observed parent of the generated DUT instance instead.
            wrappers = {signal.scope[:-1] for signal in signals
                        if signal.scope and signal.scope[-1] == "u_dut"}
        if len(wrappers) != 1:
            raise ValueError(f"cannot uniquely locate {self.top}_tb in waveform; use --wave-view all or empty")
        wrapper = next(iter(wrappers))
        if authored is not None:
            from fnmatch import fnmatchcase
            if not isinstance(authored, dict) or authored.get("schema_version") != 1:
                raise ValueError("unsupported authored waveform layout schema")
            definitions = authored.get("groups")
            if not isinstance(definitions, list) or not definitions:
                raise ValueError("authored waveform layout requires groups")
            available = {".".join((*signal.scope[len(wrapper):], signal.name)): signal
                         for signal in signals if signal.scope[:len(wrapper)] == wrapper}
            chosen, missing, seen = [], [], set()
            for group in definitions:
                if not isinstance(group, dict):
                    raise ValueError("invalid authored waveform group")
                label, patterns = group.get("name"), group.get("signals")
                if (not isinstance(label, str) or not label.strip() or not label.isprintable()
                        or not isinstance(patterns, list) or not patterns):
                    raise ValueError("invalid authored waveform group name or signals")
                entries = []
                for pattern in patterns:
                    if not isinstance(pattern, str) or not pattern or any(c.isspace() for c in pattern):
                        raise ValueError("invalid authored waveform signal pattern")
                    matches = ([available[pattern]] if pattern in available else
                               [signal for name, signal in available.items() if fnmatchcase(name, pattern)])
                    if not matches:
                        missing.append(pattern)
                    for signal in matches:
                        if signal.path not in seen:
                            entries.append(signal)
                            seen.add(signal.path)
                if entries:
                    chosen.append((label, entries))
            if not chosen:
                raise ValueError("no authored layout signals found in waveform")
            return chosen, missing
        direct = {s.name: s for s in signals if s.scope == wrapper}
        dut = {s.name: s for s in signals if s.scope == (*wrapper, "u_dut")}
        chosen: list[tuple[str, list[WaveSignal]]] = []
        seen: set[str] = set()
        missing: list[str] = []

        def add(label: str, names) -> None:
            """Add existing names only, reporting unresolved metadata separately."""
            entries = []
            for name in names:
                if not name:
                    continue
                signal = direct.get(name) or dut.get(name)
                if signal is None:
                    if name not in missing:
                        missing.append(name)
                elif signal.path not in seen:
                    entries.append(signal)
                    seen.add(signal.path)
            if entries:
                chosen.append((label, entries))

        if mode == "ports":
            add("DUT ports", self.ports)
        else:
            bindings = self.config.get("verification_interfaces", {})
            clocks = [item.get(key) for item in self.config.get("clock_domains", ()) for key in ("clock", "reset")]
            clocks.extend(item.get("clock") for item in bindings.values())
            add("Clock and reset", clocks)
            add("RTL parameters", list(dict.fromkeys([*self.parameters,
                *(s.name for s in (*direct.values(), *dut.values()) if s.kind == "parameter")])))
            protocol_fields = {
                "reg_iface": ("reg_req_valid", "reg_req_write", "reg_req_addr", "reg_req_wdata", "reg_req_wstrb",
                              "reg_rsp_ready", "reg_rsp_error", "reg_rsp_rdata"),
                "tlul": ("a_valid", "a_ready", "a_opcode", "a_param", "a_size", "a_source", "a_address", "a_mask", "a_data",
                         "d_valid", "d_ready", "d_opcode", "d_source", "d_size", "d_data", "d_error"),
                "axi_lite": tuple("axi_" + field for field in ("awaddr", "awprot", "awvalid", "awready", "wdata", "wstrb",
                            "wvalid", "wready", "bresp", "bvalid", "bready", "araddr", "arprot", "arvalid", "arready",
                            "rdata", "rresp", "rvalid", "rready")),
            }.get(self.request.interface, ())
            banks = self.config.get("csr_banks")
            if banks is None:
                # Match the conventional flattened single-bank signals only if present.
                banks = {item["name"]: {} for item in self.config.get("clock_domains", ())
                         if any(item["name"] + "_" + field in direct for field in protocol_fields)}
            for bank in sorted(banks):
                add("CSR - " + bank, (bank + "_" + field for field in protocol_fields))
            for direction in ("input", "output"):
                for name, binding in bindings.items():
                    if binding["direction"] == direction:
                        add(direction.capitalize() + " - " + name,
                            [binding.get("valid"), binding.get("ready"), *binding.get("fields", {}).values()])
            add("Other DUT ports", self.ports)
        if not chosen:
            raise ValueError("no requested signals found in waveform; use --wave-view all to inspect the hierarchy")
        return chosen, missing

    @staticmethod
    def write_layout(layout: Path, viewer: str, groups: list[tuple[str, list[WaveSignal]]]) -> None:
        """Publish the viewer's documented command/save-file format."""
        if viewer == "surfer":
            lines = []
            for title, entries in groups:
                lines.extend(["divider_add " + title, *("variable_add " + signal.path for signal in entries)])
            lines.append("zoom_fit")
        elif viewer == "gtkwave":
            lines = ["[*] FlexSoC generated GTKWave layout"]
            for title, entries in groups:
                lines.append("@800200\n-" + title)
                for signal in entries:
                    lines.extend(["@28" if signal.width == 1 else "@22", signal.gtk_path])
                lines.append("@1000200\n-" + title)
        else:
            raise ValueError(f"unsupported waveform viewer: {viewer}")
        WaveformViewer.atomic_text(layout, "\n".join(lines) + "\n")

    def prepare(self, wave: Path) -> dict:
        """Validate the dump, prepare a layout, and return measured derived artifacts."""
        req = self.request
        if (req.viewer not in {"surfer", "gtkwave"} or req.wave_format not in {"auto", "fst", "vcd"}
                or req.wave_view not in {"functional", "ports", "all", "empty"}
                or req.display_backend not in {"auto", "x11", "wayland"}):
            raise ValueError("invalid waveform viewer options")
        suffix = ".sucl" if req.viewer == "surfer" else ".gtkw"
        custom = req.wave_layout.expanduser().absolute() if req.wave_layout is not None else None
        if custom is not None and (custom.suffix not in {suffix, ".json"} or custom.is_symlink() or not custom.is_file()):
            raise ValueError(f"custom {req.viewer} layout must be a regular {suffix} or .json file")
        authored = None
        if custom is not None and custom.suffix == ".json":
            authored = json.loads(custom.read_text(encoding="utf-8"))
            if not isinstance(authored, dict):
                raise ValueError("authored waveform layout must be a JSON object")
        start = time.monotonic()
        directory = wave.parent / "viewer"
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError(f"unsafe viewer directory: {directory}")
        directory.mkdir(exist_ok=True)
        import fcntl
        fd = os.open(directory / ".prepare.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            vcd, signals, details = self.convert(wave, directory)
            effective_format = ("vcd" if req.viewer == "surfer" else "fst") if req.wave_format == "auto" else req.wave_format
            displayed = vcd if effective_format == "vcd" else wave
            if custom is not None and authored is None:
                layout = custom
                groups, missing = [], []
                selected = None
            else:
                groups, missing = self.groups(signals, authored)
                layout = directory / ("wave" + suffix)
                self.write_layout(layout, req.viewer, groups)
                selected = sum(len(entries) for _, entries in groups)
            details.update(format=effective_format, waveform=str(displayed), layout=str(layout),
                           view="authored" if authored is not None else req.wave_view,
                           custom_layout=req.wave_layout is not None,
                           layout_source=str(custom) if custom is not None else None,
                           selected_signals=selected, missing_signals=missing,
                           groups=[{"name": title, "signals": [s.path for s in entries]} for title, entries in groups],
                           fst_bytes=wave.stat().st_size, vcd_bytes=vcd.stat().st_size,
                           layout_bytes=layout.stat().st_size, preparation_seconds=time.monotonic() - start,
                           requested_backend=req.display_backend, viewer_directory=str(directory))
            self.atomic_text(directory / "viewer.json", json.dumps(details, indent=2) + "\n")
        return details

    @staticmethod
    def display_environment(backend: str, env: dict[str, str]) -> tuple[str, dict[str, str]]:
        """Choose a graphical backend for the child process only."""
        child = dict(env)
        wayland = child.get("WAYLAND_DISPLAY", "wayland-0")
        runtime = child.get("XDG_RUNTIME_DIR")
        path = Path(wayland) if Path(wayland).is_absolute() else Path(runtime) / wayland if runtime else None
        wsl = bool(child.get("WSL_DISTRO_NAME") or child.get("WSL_INTEROP"))
        try:
            wsl = wsl or "microsoft" in Path("/proc/sys/kernel/osrelease").read_text().lower()
        except OSError:
            pass
        if backend == "auto" and wsl and child.get("DISPLAY"):
            backend = "x11"
        if backend in {"auto", "wayland"}:
            usable = False
            if path is not None and path.is_socket():
                try:
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                        client.settimeout(0.25)
                        client.connect(str(path))
                    usable = True
                except OSError:
                    pass
            if usable:
                backend = "wayland"
            elif backend == "auto" and child.get("DISPLAY"):
                backend = "x11"
            else:
                raise RuntimeError("no usable Wayland socket or X11 display; check WSLg or select --display-backend x11")
        child.pop("WAYLAND_SOCKET", None)  # inherited descriptor is not passed to Popen
        if backend == "x11":
            if not child.get("DISPLAY"):
                raise RuntimeError("X11 requested but DISPLAY is unset")
            child.pop("WAYLAND_DISPLAY", None)
            child["GDK_BACKEND"] = "x11"
        elif backend == "wayland":
            child.pop("DISPLAY", None)
            child["WAYLAND_DISPLAY"] = wayland
            child["GDK_BACKEND"] = "wayland"
        else:
            raise ValueError(f"unsupported display backend: {backend}")
        return backend, child

    @staticmethod
    def launch(req: RTLTestsRequest, details: dict) -> tuple[str, int, Path]:
        """Launch the actual viewer and report process startup, not GUI readiness."""
        executable = shutil.which(req.viewer)
        if not executable:
            raise FileNotFoundError(f"waveform viewer not installed: {req.viewer}")
        backend, env = WaveformViewer.display_environment(req.display_backend, os.environ)
        wave = Path(details["waveform"])
        layout = Path(details["layout"])
        directory = Path(details["viewer_directory"])
        argv = ((executable, "--command-file", str(layout), str(wave)) if req.viewer == "surfer"
                else (executable, "--rcvar", "do_initial_zoom_fit 1", str(wave), str(layout)))
        viewer_log = directory / f"viewer-{req.viewer}-{uuid.uuid4().hex}.log"
        with viewer_log.open("x", encoding="utf-8") as stream:
            process = ExecutionContext.current().processes.launch(argv, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                                       stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
        time.sleep(0.35)
        code = process.poll()
        details.update(display_backend=backend, viewer_command=list(argv), viewer_log=str(viewer_log))
        WaveformViewer.atomic_text(directory / "viewer.json", json.dumps(details, indent=2) + "\n")
        if code not in (None, 0):
            raise RuntimeError(f"{req.viewer} exited with code {code}; log: {viewer_log}")
        return ("STARTED" if code is None else "EXITED"), process.pid, viewer_log
