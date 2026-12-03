"""Optional compiler/process adapter; never imported by production calculations."""

from __future__ import annotations

from datetime import datetime, timezone
from collections import Counter
from contextlib import contextmanager
import ctypes
from hashlib import sha256
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
from threading import RLock
from typing import Sequence

from .parser import ParseError, parse_output


class OracleError(RuntimeError):
    pass


_ERROR_MODE_LOCK = RLock()


@contextmanager
def child_error_mode():
    """Suppress Windows crash dialogs in children, restoring the launcher mode.

    SetErrorMode is inherited by a new process. Use only UI-suppression flags;
    never SEM_NOALIGNMENTFAULTEXCEPT, which would hide an actual alignment fault.
    The lock serializes this module's launches while the process-wide mode is set.
    """
    if platform.system() != "Windows":
        yield {"applied": False, "reason": "not Windows"}
        return
    with _ERROR_MODE_LOCK:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetErrorMode.restype = ctypes.c_uint
        kernel.SetErrorMode.argtypes = [ctypes.c_uint]
        kernel.SetErrorMode.restype = ctypes.c_uint
        previous = kernel.GetErrorMode()
        requested = previous | 0x0001 | 0x0002
        kernel.SetErrorMode(requested)
        try:
            yield {"applied": True, "previous": previous, "inherited": requested,
                   "flags": ["SEM_FAILCRITICALERRORS", "SEM_NOGPFAULTERRORBOX"],
                   "scope": "launcher and inherited child; parent restored; no registry changes"}
        finally:
            kernel.SetErrorMode(previous)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _execute(command: Sequence[str], work: Path, timeout: float, *, stdin: str = "") -> dict:
    if timeout <= 0:
        raise ValueError("Timeout must be positive")
    metadata = {"command": list(command), "cwd": str(work.resolve()),
                "started_utc": datetime.now(timezone.utc).isoformat(), "timeout_seconds": timeout,
                "os": platform.system(), "os_version": platform.version(),
                "architecture": platform.machine()}
    try:
        with child_error_mode() as mode:
            metadata["windows_error_mode"] = mode
            process = subprocess.run(command, cwd=work, input=stdin.encode("utf-8"), capture_output=True,
                                     timeout=timeout, check=False)
        metadata.update(returncode=process.returncode, timed_out=False)
        stdout, stderr = process.stdout, process.stderr
    except subprocess.TimeoutExpired as exc:
        metadata.update(returncode=None, timed_out=True)
        stdout, stderr = exc.stdout or b"", exc.stderr or b""
    except OSError as exc:
        metadata.update(returncode=None, timed_out=False, launch_error=str(exc))
        stdout, stderr = b"", str(exc).encode("utf-8", errors="replace")
    (work / "stdout.log").write_bytes(stdout)
    (work / "stderr.log").write_bytes(stderr)
    metadata["finished_utc"] = datetime.now(timezone.utc).isoformat()
    return metadata


def compile_oracle(source: Path, build_dir: Path, *, compiler: str = "gfortran",
                   extra_flags: Sequence[str] = (), timeout: float = 120,
                   executable_name: str = "datcom.exe") -> Path:
    """One recorded compile attempt, no source patching or silent flag retries."""
    if Path(executable_name).name != executable_name or not executable_name.lower().endswith(".exe"):
        raise ValueError("Executable name must be a local .exe filename")
    resolved = shutil.which(compiler)
    if resolved is None:
        raise OracleError(f"Compiler not found: {compiler}. Expected-output mode remains available.")
    source = source.resolve(strict=True)
    source_sha256_before = sha256(source.read_bytes()).hexdigest()
    build_dir = build_dir.resolve()
    build_dir.mkdir(parents=True, exist_ok=False)
    version = subprocess.run([resolved, "--version"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=10, check=False)
    executable = build_dir / executable_name
    command = [resolved, "-std=legacy", *extra_flags, str(source), "-o", str(executable)]
    metadata = _execute(command, build_dir, timeout)
    metadata.update(source=str(source), source_sha256=sha256(source.read_bytes()).hexdigest(),
                    source_sha256_before=source_sha256_before,
                    compiler_version=version.stdout, compiler_version_stderr=version.stderr)
    metadata["source_unchanged"] = metadata["source_sha256"] == source_sha256_before
    diagnostics = (build_dir / "stderr.log").read_text(encoding="utf-8").splitlines()
    metadata["warning_count"] = sum(line.startswith("Warning:") for line in diagnostics)
    metadata["error_count"] = sum(line.startswith(("Error:", "Fatal Error:")) for line in diagnostics)
    metadata["warning_messages"] = dict(Counter(line for line in diagnostics if line.startswith("Warning:")))
    metadata["status"] = ("compiled" if metadata["returncode"] == 0 and executable.is_file()
                          and metadata["source_unchanged"] else "failed")
    if executable.is_file():
        metadata["executable_sha256"] = sha256(executable.read_bytes()).hexdigest()
    write_json(build_dir / "build.json", metadata)
    if metadata["status"] != "compiled":
        raise OracleError(f"Compilation failed; see {build_dir / 'build.json'} and stderr.log")
    return executable


def run_deck(executable: Path, deck: Path, run_dir: Path, *, timeout: float = 60) -> Path:
    executable = executable.resolve(strict=True)
    return run_command([str(executable)], deck, run_dir, timeout=timeout,
                       executable_sha256=sha256(executable.read_bytes()).hexdigest())


def run_command(command: Sequence[str], deck: Path, run_dir: Path, *, timeout: float = 60,
                executable_sha256: str | None = None) -> Path:
    """Internal process adapter, also testable with controlled child processes."""
    deck = deck.resolve(strict=True)
    run_dir = run_dir.resolve()
    run_dir.mkdir(parents=True, exist_ok=False)
    input_bytes = deck.read_bytes()
    # Each process owns a fresh temporary working directory. Archive evidence
    # before cleanup; the returned output/JSON paths are durable, not temporary.
    with tempfile.TemporaryDirectory(prefix=".work-", dir=run_dir) as temporary:
        work = Path(temporary).resolve()
        work.relative_to(run_dir)  # Verify cleanup stays inside this new run directory.
        output = work / "datcom.out"
        existed = output.exists()
        if existed:
            raise OracleError("Fresh temporary directory unexpectedly contains datcom.out")
        (work / "input.inp").write_bytes(input_bytes)
        metadata = _execute(command, work, timeout, stdin="input.inp\n\n")
        generated = output.is_file()
        metadata.update(isolated_temporary_directory=True, output_existed_before=existed,
                        output_generated=generated, output_size_bytes=None,
                        output_mtime_ns=None, output_mtime_utc=None)
        if generated:
            stamp = output.stat()
            metadata.update(output_mtime_ns=stamp.st_mtime_ns,
                            output_size_bytes=stamp.st_size,
                            output_sha256=sha256(output.read_bytes()).hexdigest(),
                            output_mtime_utc=datetime.fromtimestamp(stamp.st_mtime, timezone.utc).isoformat())
        for artifact in work.iterdir():
            if artifact.is_file():
                shutil.copy2(artifact, run_dir / artifact.name)
    metadata.update(input_source=str(deck), input_sha256=sha256(input_bytes).hexdigest(),
                    input_transformation="none", executable_sha256=executable_sha256,
                    archive_directory=str(run_dir), stdout_log=str(run_dir / "stdout.log"),
                    stderr_log=str(run_dir / "stderr.log"))
    output = run_dir / "datcom.out"
    failure = None
    if metadata["returncode"] != 0:
        failure = "timeout" if metadata.get("timed_out") else "process failed"
    elif not output.is_file():
        failure = "datcom.out was not produced"
    else:
        metadata["output_sha256"] = sha256(output.read_bytes()).hexdigest()
        try:
            parsed = parse_output(output)
            parsed.write(run_dir / "reference.json")
        except (ParseError, OSError) as exc:
            failure = str(exc)
    metadata.update(status="failed" if failure else "completed", failure=failure)
    write_json(run_dir / "run.json", metadata)
    if failure:
        raise OracleError(f"Oracle {failure}; see {run_dir / 'run.json'}")
    return output
