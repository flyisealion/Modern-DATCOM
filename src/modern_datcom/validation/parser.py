"""Lossless output archive and explicit, fixed-column aerodynamic tables.

Static/dynamic/downwash layouts: datcom.f INTERM (15414 ff.), SWRITE;
units and symbols: Volume I section 6, printed pp.91–96. Other numeric
records remain labelled uninterpreted: parsing is not method implementation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
import math
from pathlib import Path
import re


class ParseError(ValueError):
    """A recognized output structure is malformed or incomplete."""


UNSIGNED = r"(?:\d+\.\d*|\.\d+|\d+)(?:[EDed][+-]?\d+)?"
NUMBER = rf"[+-]?{UNSIGNED}"
NUMBER_RE = re.compile(rf"^{NUMBER}$")
TOKEN_RE = re.compile(rf"(?:(?<![A-Za-z_])[+-]{UNSIGNED}|(?<![A-Za-z0-9_.])(?:{UNSIGNED}|NDM|NA|\*{{2,}}|[+-]?(?:NaN|Inf(?:inity)?)))(?![A-Za-z_])", re.I)
DUMP_RE = re.compile(rf"([A-Za-z][A-Za-z0-9]*)\(\s*(\d+)\)\s*=\s*({NUMBER}|\*+|NaN|[+-]?Infinity)", re.I)


@dataclass(frozen=True)
class Cell:
    raw: str
    value: float | None
    status: str


def parse_cell(raw: str) -> Cell:
    token = raw.strip()
    if not token:
        return Cell(raw, None, "blank")
    if token in ("NDM", "NA"):
        return Cell(raw, None, "no_datcom_method" if token == "NDM" else "not_applicable")
    if set(token) == {"*"}:
        return Cell(raw, None, "overflow")
    if token.lower().lstrip("+-") in ("nan", "inf", "infinity"):
        return Cell(raw, None, "nonfinite")
    if not NUMBER_RE.fullmatch(token):
        raise ParseError(f"Invalid numeric field: {raw!r}")
    value = float(token.replace("D", "E").replace("d", "e"))
    return Cell(raw, value if math.isfinite(value) else None,
                "value" if math.isfinite(value) else "nonfinite")


@dataclass
class Table:
    kind: str
    columns: list[str]
    header_line: int
    context: dict
    rows: list[dict] = field(default_factory=list)


@dataclass
class ReferenceOutput:
    schema_version: int
    source_path: str
    source_sha256: str
    complete: bool
    tables: list[Table]
    dumps: list[dict]
    uninterpreted_numeric_records: list[dict]
    diagnostics: list[dict]
    raw_lines: list[str]

    def to_dict(self) -> dict:
        return asdict(self)

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, allow_nan=False) + "\n", encoding="utf-8")


# Cell blocks include padding where SWRITE can substitute A4 NDM/NA strings.
# Boundaries follow INTERM's FOR, FOR2 and FOR3, not whitespace splitting.
LAYOUTS = {
    "static": (["ALPHA", "CD", "CL", "CM", "CN", "CA", "XCP", "CLA", "CMA", "CYB", "CNB", "CLB"],
               [0, 8, 17, 26, 36, 44, 53, 62, 75, 88, 101, 114, 127]),
    "dynamic": (["ALPHA", "CLQ", "CMQ", "CLAD", "CMAD", "CLP", "CYP", "CNP", "CNR", "CLR"],
                [0, 10, 23, 36, 50, 63, 76, 89, 102, 115, 128]),
    "downwash": (["ALPHA", "Q/QINF", "EPSLON", "D(EPSLON)/D(ALPHA)"],
                 [34, 43, 53, 63, 76]),
}
FLIGHT_COLUMNS = ["MACH", "ALTITUDE", "VELOCITY", "PRESSURE", "TEMPERATURE", "REYNOLDS_PER_LENGTH",
                  "SREF", "CBARR", "BLREF", "XCG", "ZCG"]
# FLT header locations are preserved with their original units line.
FLIGHT_BOUNDS = [1, 8, 19, 30, 43, 55, 75, 88, 99, 109, 119, 129]


def _context_copy(context: dict) -> dict:
    return json.loads(json.dumps(context))


def parse_output(path: Path, *, require_complete: bool = True) -> ReferenceOutput:
    raw = path.read_bytes()
    try:
        lines = raw.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise ParseError(f"Non-ASCII legacy output: {path}") from exc
    complete = any(re.fullmatch(r"\s*1?\s*END OF JOB\.?\s*", line) for line in lines)
    if require_complete and not complete:
        raise ParseError("Missing END OF JOB: output may be truncated or execution failed")
    fatal = next((line for line in lines if re.search(
        r"THIS CASE NOT RUN|THIS CASE ABORTED|NAMELIST INPUT ERROR|^-ERROR--", line.strip())), None)
    if fatal:
        raise ParseError(f"Legacy calculation failed: {fatal.strip()}")
    tables: list[Table] = []
    dumps: list[dict] = []
    records: list[dict] = []
    diagnostics: list[dict] = []
    context: dict = {"case_id": None, "configuration": None, "derivative_units": None,
                     "flight": {}, "flight_units_raw": None}
    case_ids = {line.strip()[7:].strip() for line in lines if line.strip().startswith("CASEID ")}
    table: Table | None = None
    bounds: list[int] = []
    output_active = False
    flight_pending = False
    section_heading = None
    for index, line in enumerate(lines):
        number = index + 1
        stripped = line.strip()
        if "AUTOMATED STABILITY AND CONTROL METHODS" in line:
            table = None
            output_active = True
            context = {"case_id": context["case_id"], "configuration": None,
                       "derivative_units": None, "flight": {}, "flight_units_raw": None}
            flight_pending = False
            section_heading = None
            continue
        if "THE FOLLOWING IS A LIST OF ALL INPUT CARDS" in line:
            output_active = False
            table = None
        if stripped.startswith("CASEID "):
            context["case_id"] = stripped[7:].strip()
        elif output_active and stripped in case_ids:
            context["case_id"] = stripped
        if output_active and ("CONFIGURATION" in line or " TRIM WITH " in line) and not line.startswith("0"):
            context["configuration"] = stripped
        if re.search(r"PER (DEGREE|RADIAN)", line):
            context["derivative_units"] = "per_degree" if "PER DEGREE" in line else "per_radian"
        if output_active and "FLIGHT CONDITIONS" in line:
            flight_pending = True
            table = None
        if flight_pending and "/SEC" in line:
            context["flight_units_raw"] = stripped
        if flight_pending and re.match(r"^0\s+[+-]?[\d.]", line):
            try:
                context["flight"] = {name: asdict(parse_cell(line[a:b])) for name, a, b in
                                     zip(FLIGHT_COLUMNS, FLIGHT_BOUNDS, FLIGHT_BOUNDS[1:])}
            except ParseError as exc:
                raise ParseError(f"Flight header line {number}: {exc}") from exc
            flight_pending = False
            continue
        kind = None
        if re.match(r"^0\s*ALPHA\s+CD\s+CL\s+CM\s+CN\s+CA\s+XCP\s+CLA\b", line):
            kind = "static"
        elif re.match(r"^0\s*ALPHA\s+CLQ\s+CMQ\s+CLAD\s+CMAD\b", line):
            kind = "dynamic"
        elif re.match(r"^0\s*ALPHA\s+Q/QINF\s+EPSLON", line):
            kind = "downwash"
        if kind:
            columns, bounds = LAYOUTS[kind]
            table = Table(kind, columns.copy(), number, _context_copy(context))
            tables.append(table)
            continue
        if table is not None:
            # Empty carriage-control lines separate headings from data.
            if stripped in ("", "0"):
                continue
            first = line[bounds[0]:bounds[1]].strip()
            if NUMBER_RE.fullmatch(first):
                try:
                    values = {name: asdict(parse_cell(line[a:b])) for name, a, b in
                              zip(table.columns, bounds, bounds[1:])}
                except ParseError as exc:
                    raise ParseError(f"{table.kind} table line {number}: {exc}") from exc
                if line[bounds[-1]:].strip():
                    raise ParseError(f"Unexpected data beyond {table.kind} columns at line {number}")
                table.rows.append({"line": number, "values": values})
                continue
            if re.match(r"^\s+[+-]?(?:\d|\.|NaN|Inf)", line, re.I):
                raise ParseError(f"Malformed alpha at line {number}: {first!r}")
            table = None
        matches = list(DUMP_RE.finditer(line))
        if matches and not DUMP_RE.sub("", line).strip():
            for m in matches:
                dumps.append({"line": number, "array": m[1], "index": int(m[2]),
                              "cell": asdict(parse_cell(m[3]))})
            continue
        if output_active:
            if re.search(r"EXTRAPOLAT|WARNING|ERROR|\*NOTE|LACK OF CONTROL|NO DATCOM METHODS", line):
                diagnostics.append({"line": number, "text": line})
            # Preserve positions and nonnumeric template for every other numeric
            # output record; no coefficient meanings or missing cells are inferred.
            tokens = list(TOKEN_RE.finditer(line))
            if not tokens and re.search(r"INCREMENT|COEFFICIENT|CENTER-OF-PRESSURE", line):
                section_heading = " ".join(line.strip(" 0-").split())
            if tokens and any("." in m[0] or "E" in m[0].upper() for m in tokens):
                records.append({"line": number, "context": _context_copy(context),
                                "section_heading": section_heading,
                                "template": " ".join(TOKEN_RE.sub("#", line).split()),
                                "tokens": [{"start": m.start(), "end": m.end(),
                                            "cell": asdict(parse_cell(m[0]))} for m in tokens]})
    if any(not table.rows for table in tables):
        raise ParseError("Recognized table has no data rows")
    if not tables and not records and not dumps:
        raise ParseError("No reference numeric data extracted")
    return ReferenceOutput(1, path.as_posix(), sha256(raw).hexdigest(), complete,
                           tables, dumps, records, diagnostics, lines)


def semantic_data(output: ReferenceOutput | dict) -> dict:
    """Stable comparison view; ignore banners, padding and physical line numbers."""
    data = output.to_dict() if isinstance(output, ReferenceOutput) else output

    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items()
                    if key not in {"raw", "line", "header_line", "start", "end"}}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value

    return clean({key: data[key] for key in ("tables", "dumps", "uninterpreted_numeric_records")})


def semantic_digest(output: ReferenceOutput | dict) -> str:
    payload = json.dumps(semantic_data(output), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode("utf-8")).hexdigest()
