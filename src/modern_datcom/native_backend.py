"""Recorded execution of Original Digital DATCOM; no aerodynamic equations."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid

from .validation.oracle import child_error_mode
from .validation.parser import ParseError, ReferenceOutput, parse_output


BACKEND_ID = "original-digital-datcom"
SOURCE_SHA256 = "03eb47b94bdcb3aa0865b34fd496c67d4b65bec4ee6e4635ae3cb2c3de8d1a88"
_launch_process = subprocess.Popen

# OUTPT1 FORMAT 1480/1490. Preserve the fixed columns: PRCSID also prints
# free-text case titles in this area, but uses a different centering rule.
_POWER_BANNERS = {
    " " * 31 + "PROPELLER POWER EFFECTS INCLUDED IN THE LONGITUDINAL STABILITY RESULTS": "propeller",
    " " * 34 + "JET POWER EFFECTS INCLUDED IN THE LONGITUDINAL STABILITY RESULTS": "jet",
}


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False,
                               default=str) + "\n", encoding="utf-8")


def parse_native_output(path: Path) -> ReferenceOutput:
    """Annotate native page headings without changing the pinned legacy parser.

    A user CASEID may itself contain CONFIGURATION. It must never overwrite
    the actual BODY/WING/BWH heading used to identify a result table.
    """
    output=parse_output(path)
    page_starts=[i for i,line in enumerate(output.raw_lines)
                 if 'AUTOMATED STABILITY AND CONTROL METHODS' in line]
    propulsion_groups = {}
    for table in output.tables:
        start=max((i for i in page_starts if i<table.header_line),default=-1)
        heading=None;heading_line=None
        if start>=0:
            for i in range(start+1,min(start+8,table.header_line-1)):
                text=output.raw_lines[i].strip()
                if (re.fullmatch(r'(?:DATCOM )?(?:BODY|WING|HORIZONTAL TAIL|VERTICAL TAIL|VENTRAL FIN|CANARD|TWIN).*CONFIGURATION',text)
                        or text=='LOW ASPECT RATIO WINGS AND WING-BODY COMBINATIONS'
                        or text.startswith('TRIM WITH ')):
                    heading=text;heading_line=i+1;break
        table.context['legacy_parser_configuration']=table.context.get('configuration')
        table.context['configuration']=heading or 'UNKNOWN — inspect original page heading'
        table.context['configuration_heading_line']=heading_line
        if heading_line is None or table.kind not in ("static", "downwash"):
            continue
        # A static table and a downwash table can share this single page header.
        effects = {}
        for pos in range(heading_line, table.header_line - 1):
            line = output.raw_lines[pos].rstrip()
            if not line or "FLIGHT CONDITIONS" in line:
                break
            effect = _POWER_BANNERS.get(line)
            if effect:
                effects[effect] = pos + 1
        if effects:
            table.context["power_effect_lines"] = effects
        flight = tuple((key, cell["raw"]) for key, cell in sorted(table.context["flight"].items()))
        group = (table.context.get("case_id"), heading, table.kind, flight,
                 table.context.get("flight_units_raw"), table.context.get("derivative_units"))
        propulsion_groups.setdefault(group, []).append(table)
    for tables in propulsion_groups.values():
        if any(t.context.get("power_effect_lines") for t in tables):
            for t in tables:
                if not t.context.get("power_effect_lines"):
                    t.context["power_banner_absent_in_comparison"] = True
    return output


@dataclass(frozen=True)
class NativeEngine:
    executable: Path
    sha256: str
    label: str
    source_sha256: str | None = None
    runtime_files: tuple[tuple[str, str], ...] = ()
    build: str | None = None

    @classmethod
    def bundled(cls, root: Path) -> "NativeEngine":
        directory = Path(root) / "data/native_backend/runtime"
        info = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if info.get("source_sha256") != SOURCE_SHA256:
            raise ValueError("Bundled engine has an unexpected Original source identity")
        exe = directory / "datcom.exe"
        engine = cls(exe, info["executable_sha256"], "Original Digital DATCOM — gfortran baseline",
                     info["source_sha256"], tuple(sorted(info["runtime_files"].items())),
                     info.get("compiler_version"))
        engine.verify()
        return engine

    @classmethod
    def external(cls, path: Path) -> "NativeEngine":
        path = Path(path).resolve(strict=True)
        if not path.is_file():
            raise ValueError("Engine must be an executable file")
        return cls(path, digest(path.read_bytes()), "External DATCOM executable — build not authenticated")

    def verify(self) -> None:
        if digest(self.executable.read_bytes()) != self.sha256:
            raise ValueError("Engine executable hash changed; select/verify the engine again")
        for name, expected in self.runtime_files:
            if Path(name).name != name:
                raise ValueError("Unsafe runtime manifest path")
            if digest((self.executable.parent / name).read_bytes()) != expected:
                raise ValueError(f"Engine runtime hash mismatch: {name}")

    def to_dict(self) -> dict:
        return dict(backend=BACKEND_ID, **asdict(self))


@dataclass(frozen=True)
class NativeRunRequest:
    input_bytes: bytes
    engine: NativeEngine
    timeout_seconds: float = 60.0
    input_name: str = "manual.inp"
    fixed_stick: bool = False
    fixed_control_csv: bytes | None = None
    automatic_controls: bool = False
    min_margin_percent: float = 0.0
    published_cg_m: tuple[float, float] | None = None

    def validate(self) -> None:
        if not math.isfinite(self.min_margin_percent) or self.min_margin_percent < 0:
            raise ValueError("要求静的余裕には非負の有限値を指定してください。")
        if self.published_cg_m is not None:
            lo, hi = self.published_cg_m
            if not all(map(math.isfinite, (lo, hi))) or lo > hi:
                raise ValueError("飛行規程の重心前限・後限を入力原点からの距離 [m] で確認してください。")
        if self.automatic_controls and not self.fixed_stick:
            raise ValueError("舵角別の全機解析には舵固定解析が必要です。")
        if self.fixed_control_csv is not None and not self.fixed_stick:
            raise ValueError("固定舵角ポーラを使用するには舵固定追加解析を選択してください。")
        if not self.input_bytes.strip() or b"\0" in self.input_bytes:
            raise ValueError("Provide a nonempty DATCOM input deck without NUL bytes")
        self.input_bytes.decode("ascii")
        if not math.isfinite(self.timeout_seconds) or not 0 < self.timeout_seconds <= 3600:
            raise ValueError("Timeout must be finite and between 0 and 3600 seconds")
        self.engine.verify()


@dataclass(frozen=True)
class NativeRunResult:
    status: str
    reason: str
    archive: Path
    metadata: dict
    output: ReferenceOutput | None = None

    @property
    def successful(self) -> bool:
        return self.status == "COMPLETED"


def run_native(request: NativeRunRequest, archive_root: Path, *,
               cancel: threading.Event | None = None) -> NativeRunResult:
    """Run one immutable deck. Every invocation owns its process and workspace."""
    request.validate()
    archive_root = Path(archive_root).resolve()
    archive_root.mkdir(parents=True, exist_ok=True)
    archive = archive_root / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:12])
    archive.mkdir()
    (archive / "input.inp").write_bytes(request.input_bytes)
    metadata = dict(schema="original-datcom-run/1", input_name=request.input_name,
                    input_sha256=digest(request.input_bytes), engine=request.engine.to_dict(),
                    started_utc=datetime.now(timezone.utc).isoformat(),
                    timeout_seconds=request.timeout_seconds, returncode=None,
                    timed_out=False, cancelled=False, output_generated=False,
                    output_size_bytes=None, output_mtime_ns=None, parser_status="NOT_RUN",
                    input_transformation="none", isolated_temporary_directory=True,
                    reference_policy="Distributed expected remains primary regression evidence; this is an actual named-engine calculation")
    status, reason, parsed = "FAILED", "Process was not started", None
    with tempfile.TemporaryDirectory(prefix=".datcom-", dir=archive) as temporary:
        work = Path(temporary)
        (work / "input.inp").write_bytes(request.input_bytes)
        output_path = work / "datcom.out"
        metadata["output_existed_before"] = output_path.exists()
        if metadata["output_existed_before"]:
            raise RuntimeError("Fresh workspace unexpectedly contains datcom.out")
        stdout_path, stderr_path = work / "stdout.log", work / "stderr.log"
        try:
            with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
                if cancel is not None and cancel.is_set():
                    metadata["cancelled"] = True
                    status, reason = "CANCELLED", "Cancelled before process launch"
                else:
                    # Only the launch is under the process-wide Windows mode lock.
                    with child_error_mode() as mode:
                        metadata["windows_error_mode"] = mode
                        process = _launch_process([str(request.engine.executable.resolve())], cwd=work,
                            stdin=subprocess.PIPE, stdout=stdout, stderr=stderr,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    metadata["pid"] = process.pid
                    started = time.monotonic()
                    first = True
                    while True:
                        if cancel is not None and cancel.is_set():
                            metadata["cancelled"] = True
                            process.kill()
                        elif time.monotonic() - started >= request.timeout_seconds:
                            metadata["timed_out"] = True
                            process.kill()
                        try:
                            process.communicate(input=b"input.inp\n\n" if first else None, timeout=0.1)
                            break
                        except subprocess.TimeoutExpired:
                            first = False
                    metadata["returncode"] = process.returncode
                    if metadata["cancelled"]:
                        status, reason = "CANCELLED", "Calculation cancelled; prior results are not current"
                    elif metadata["timed_out"]:
                        status, reason = "TIMEOUT", "DATCOM exceeded the selected process timeout"
                    elif process.returncode != 0:
                        status, reason = "CRASH", f"DATCOM exited with return code {process.returncode}"
                    elif not output_path.is_file():
                        status, reason = "NO_OUTPUT", "DATCOM did not produce datcom.out"
                    else:
                        try:
                            parsed = parse_native_output(output_path)
                            metadata["parser_status"] = "ACCEPTED"
                            status, reason = "COMPLETED", "Original DATCOM output completed and parsed; reference agreement is not implied"
                            input_errors=[dict(line=i+1,text=line) for i,line in enumerate(parsed.raw_lines)
                                if '** ERROR **' in line and re.search(r'\b[1-9]\d*\*[A-F]\b',line)]
                            metadata['input_errors']=input_errors
                            if input_errors:
                                status, reason = 'COMPLETED_WITH_INPUT_ERRORS', 'Original CONERR reported input errors; raw output retained, numerical results are not current'
                        except (ParseError, OSError) as exc:
                            metadata["parser_status"] = "REJECTED"
                            status, reason = "OUTPUT_REJECTED", str(exc)
        except (OSError, ValueError) as exc:
            status, reason = "LAUNCH_FAILED", str(exc)
        for path in work.iterdir():
            if path.is_file():
                shutil.copy2(path, archive / path.name)
        if output_path.is_file():
            stat = output_path.stat()
            metadata.update(output_generated=True, output_size_bytes=stat.st_size,
                            output_mtime_ns=stat.st_mtime_ns,
                            output_sha256=digest(output_path.read_bytes()))
    if parsed is not None:
        parsed.source_path = (archive / "datcom.out").as_posix()
        parsed.write(archive / "parsed.json")
        metadata["diagnostics"] = parsed.diagnostics
        metadata['native_diagnostics']=[dict(line=i+1,text=line) for i,line in enumerate(parsed.raw_lines)
            if re.search(r'\*+\s*(?:WARNING|ERROR|NOTE)\b|NO DATCOM METHODS|EXTRAPOLAT',line)]
        metadata["table_count"] = len(parsed.tables)
        metadata["uninterpreted_numeric_records"] = len(parsed.uninterpreted_numeric_records)
    metadata.update(status=status, reason=reason, finished_utc=datetime.now(timezone.utc).isoformat())
    if status == "COMPLETED":
        from .native_level_flight import level_flight_report, CSV_FIELDS
        records = level_flight_report(request.input_bytes.decode("ascii"), parsed)
        if records:
            import csv
            metadata["level_flight"] = records
            with (archive / "level-flight.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(records)
    if request.fixed_stick and status == "COMPLETED":
        from .native_fixed_stick import analyze
        baseline = NativeRunResult(status, reason, archive, metadata, parsed)
        metadata["fixed_stick"] = analyze(request, baseline, cancel)
        if cancel is not None and cancel.is_set():
            status, reason = "CANCELLED", "Calculation cancelled during fixed-stick analysis"
            metadata.update(status=status, reason=reason, cancelled=True)
    write_json(archive / "run.json", metadata)
    return NativeRunResult(status, reason, archive, metadata, parsed)


class NativeResultLifecycle:
    """One input/engine revision; failed or late transactions never publish old data."""
    def __init__(self):
        self.revision = 0
        self.state = "NO_RESULT"
        self.result: NativeRunResult | None = None

    def invalidate(self):
        self.revision += 1
        self.result = None
        self.state = "RESULT_STALE"

    def begin(self) -> int:
        self.result = None
        self.state = "CALCULATION_PENDING"
        return self.revision

    def finish(self, token: int, result: NativeRunResult) -> bool:
        if token != self.revision:
            return False
        self.result = result if result.successful else None
        self.state = "RESULT_CURRENT" if result.successful else "CALCULATION_FAILED"
        return result.successful


def table_series(table, quantity: str) -> tuple[tuple[float, float] | None, ...]:
    """Plot only observed numeric cells. Preserve holes instead of joining them."""
    points = []
    for row in table.rows:
        alpha, value = row["values"]["ALPHA"], row["values"].get(quantity)
        points.append((alpha["value"], value["value"]) if value and
            alpha["status"] == value["status"] == "value" else None)
    return tuple(points)


def quantity_unit(table, quantity: str) -> str:
    if quantity == "ALPHA" or quantity == "EPSLON":
        return "deg"
    if quantity in ("CD", "CL", "CM", "CN", "CA", "Q/QINF", "D(EPSLON)/D(ALPHA)"):
        return "dimensionless"
    if quantity == "XCP":
        return "native DATCOM XCP (see raw heading)"
    convention = table.context.get("derivative_units")
    return {"per_degree": "1/degree", "per_radian": "1/rad"}.get(convention, "UNKNOWN — inspect raw heading")
