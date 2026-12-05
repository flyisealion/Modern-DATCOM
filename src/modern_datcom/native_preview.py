"""Read-only projection of explicit DATCOM cards for the native workbench.

Positions refer to the editor text. The executable always receives the deck,
including cards outside the preview subset.
"""
from dataclasses import dataclass, field, replace
import re

from modern_datcom.geometry_preview import build_aircraft_preview
from modern_datcom.native_fields import METRES
from .body_profiles import parse_records, draw_profiles

CASE_END = re.compile(r"(?im)^ *NEXT +CASE\b.*$")
GROUP = re.compile(r"(?im)^ *\$([A-Z][A-Z0-9]*)\b([^$]*?)\$")
FIELD = re.compile(r"(?i)\b([A-Z][A-Z0-9]*(?:\(\d+\))?)\s*=")
PLAN = dict(root_chord="CHRDR", tip_chord="CHRDTP", semispan="SSPN",
            exposed_semispan="SSPNE", sweep_deg="SAVSI", sweep_chord_fraction="CHSTAT",
            twist_deg="TWISTA", dihedral_deg="DHDADI")

# AIRFOL/DECODE read surface in column 6, series in 8 and designation from 10.
NACA_LINE = re.compile(r"(?im)^NACA.[WHVF][^\r\n]*")


def naca_card(surface, designation):
    code = re.sub(r"^NACA\s*", "", designation.strip().upper(), count=1)
    if surface not in ("W", "H", "V", "F"):
        raise ValueError("対象の翼面を選んでください。")
    formats = (
        ("4", r"(?:00|[1-9][1-9])[0-9]{2}"),
        ("5", r"[1-9][1-5][01][0-9]{2}"),
        ("1", r"16-[0-9]{3}"),
        ("6", r"6[345](?:A|-)[0-9]{3}"),
    )
    for series, pattern in formats:
        if re.fullmatch(pattern, code) and code[-2:] != "00":
            return f"NACA-{surface}-{series}-{code}"
    raise ValueError("番号の形式を確認してください。例：0012、2412、23012、16-212、65A004、63-215。その他の形式は原文で編集できます。")


@dataclass(frozen=True)
class Assignment:
    group: str
    name: str
    value: str
    start: int
    end: int


@dataclass
class DeckCase:
    title: str
    fields: list
    unit: str
    inherited: bool
    airfoils: tuple
    insert_at: int
    saved_body: tuple = ()
    body_profiles: dict = field(default_factory=dict)
    profile_error: str = ""

    def airfoil_cards(self, surface):
        return [card for card in self.airfoils if card.value[5].upper() == surface]

    def vector(self, group, key):
        values = []
        for field in self.fields:
            if field.group != group or field.name.split("(")[0] != key:
                continue
            index = re.search(r"\((\d+)\)", field.name)
            start = int(index[1]) - 1 if index else 0
            try:
                numbers = []
                for token in field.value.split(","):
                    count, repeated, raw = token.strip().partition("*")
                    repeat = int(count) if repeated else 1
                    if repeat < 1 or start + len(numbers) + repeat > 400:
                        return []
                    value = float((raw if repeated else count).upper().replace("D", "E"))
                    numbers.extend([value] * repeat)
            except ValueError:
                return []
            if start < 0 or start + len(numbers) > 400:
                return []
            values.extend([None] * max(0, start + len(numbers) - len(values)))
            values[start:start + len(numbers)] = numbers
        return values

    def scalar(self, group, key):
        values = self.vector(group, key)
        return values[0] if len(values) == 1 else None

    def preview(self):
        def mapped(group, mapping):
            return {key: self.scalar(group, var) for key, var in mapping.items()}

        def plan(group):
            if self.scalar(group, "TYPE") != 1 or any(
                self.scalar(group, k) not in (None, 0) for k in ("SSPNDD", "DHDADO")
            ):
                return {}
            return mapped(group, PLAN)

        source = replace(self, fields=[*self.saved_body,*self.fields]) if self.saved_body else self
        assigned = {f.name.split("(")[0] for f in source.fields if f.group == "BODY"}
        body = {k.lower(): source.vector("BODY", k) if k in assigned else None
                for k in ("X", "S", "P", "R", "ZU", "ZL")}
        nx = source.scalar("BODY","NX")
        if nx in range(2,21):
            # BODY uses only the first NX stations, also after a shorter array
            # assignment supersedes part of a previous namelist.
            body = {k: v[:int(nx)] if v else None for k,v in body.items()}
        body.update(nx=nx, method=source.scalar("BODY","METHOD") if "METHOD" in assigned else 1,
                    ellip=source.scalar("BODY","ELLIP") if "ELLIP" in assigned else 1)
        mode = {("r",):"R_ONLY", ("s",):"S_ONLY", ("r","s","p"):"R_S_P_EXPLICIT"}.get(
            tuple(k for k in ("r","s","p") if body.get(k) is not None))
        ref = mapped("SYNTHS", dict(xcg="XCG", zcg="ZCG", xw="XW", zw="ZW", aliw_deg="ALIW"))
        raw = dict(length_unit=self.unit, body=body, reference=ref, wing=plan("WGPLNF"))
        if any(f.group=="HTPLNF" for f in self.fields):
            raw["horizontal_tail"] = dict(planform=plan("HTPLNF"),
                **mapped("SYNTHS",dict(xh="XH",zh="ZH",alih_deg="ALIH")))
        if self.unit in ("cm","in"):
            scale = METRES[self.unit]
            raw["length_unit"] = "m"
            def scale_fields(values, keys):
                for key in keys:
                    if values.get(key) is not None:
                        values[key] *= scale
            scale_fields(ref, ("xcg","zcg","xw","zw"))
            tail = raw.get("horizontal_tail",{})
            scale_fields(tail, ("xh","zh"))
            for surface in (raw["wing"],tail.get("planform",{})):
                scale_fields(surface, ("root_chord","tip_chord","semispan","exposed_semispan"))
            for key in ("x","r","s","p","zu","zl"):
                if body.get(key):
                    factor = scale**2 if key=="s" else scale
                    body[key] = [v*factor if v is not None else None for v in body[key]]
        model=build_aircraft_preview(raw, body_mode=mode)
        return draw_profiles(model,source,METRES[self.unit]) if source.body_profiles and self.unit in METRES else model


def read_cases(text):
    cases = []
    offset = 0
    inherited = False
    unit = "ft"
    for end in [*CASE_END.finditer(text), None]:
        part = text[offset:end.start() if end else len(text)]
        if part.strip():
            title = re.search(r"(?im)^ *CASEID[ \t]+(.+)$", part)
            dims = re.findall(r"(?im)^ *DIM[ \t]+(\S+)", part)
            fields = []
            for group in GROUP.finditer(part):
                matches = list(FIELD.finditer(group[2]))
                for i, match in enumerate(matches):
                    raw = group[2][match.end():matches[i+1].start() if i+1<len(matches) else None]
                    value = raw.strip().rstrip(",").rstrip()
                    start = offset + group.start(2) + match.end() + len(raw)-len(raw.lstrip())
                    fields.append(Assignment(group[1].upper(), match[1].upper(), value, start, start+len(value)))
            if dims:
                unit = dims[-1].lower()
            cards = tuple(Assignment("NACA", m[0][5].upper(), m[0], offset+m.start(), offset+m.end())
                          for m in NACA_LINE.finditer(part))
            saved_body = ()
            if inherited and cases and cases[-1].unit == unit:
                prev = cases[-1]
                saved_body = prev.saved_body + tuple(f for f in prev.fields if f.group=="BODY")
            profiles, error=parse_records(part)
            if inherited and saved_body and not profiles:
                profiles=cases[-1].body_profiles
            cases.append(DeckCase(title[1].strip() if title else f"Case {len(cases)+1}", fields, unit, inherited,
                                  cards, offset+len(part),saved_body,profiles,error))
        inherited = bool(re.search(r"(?im)^ *SAVE\s*$",part))
        if end:
            offset = end.end()
    return cases
