"""Reusable method specifications and explicitly limited validation evidence.

Metadata is data, never executable formula text. Existing SourceReference,
IntermediateValue and CalculationTrace remain the shared calculation contracts.
"""
from dataclasses import dataclass, asdict
import json
from pathlib import Path
import sys

from .models import SourceReference

BASIS = {"DATCOM_EXPLICIT", "VOLUME_II_EXPLICIT", "FORTRAN_BRANCH", "CONSERVATIVE_IMPLEMENTATION"}


@dataclass(frozen=True, kw_only=True)
class EquationReference:
    equation_id: str
    expression: str
    source_ids: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class LookupReference:
    lookup_id: str
    representation: str
    interpolation: str
    data_path: str
    source_ids: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class ApplicabilityRule:
    rule_id: str
    condition: str
    basis: tuple[str, ...]
    source_ids: tuple[str, ...]
    explanation: str
    enforced: bool = True

    def __post_init__(self):
        if not self.basis or not set(self.basis) <= BASIS:
            raise ValueError("Every applicability rule needs a reviewed evidence classification")


@dataclass(frozen=True, kw_only=True)
class VariableDefinition:
    name: str
    fortran_variable: str
    meaning: str
    units: str
    producer: str
    source_ids: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class MethodDefinition:
    method_id: str
    revision: int
    sources: dict[str, SourceReference]
    call_chain: tuple[str, ...]
    inputs: tuple[VariableDefinition, ...]
    intermediates: tuple[VariableDefinition, ...]
    equations: tuple[EquationReference, ...]
    lookups: tuple[LookupReference, ...]
    applicability_rules: tuple[ApplicabilityRule, ...]
    native_unit: str
    gui_display_units: tuple[str, ...]
    unknowns: tuple[str, ...]
    validation_policy: dict

    def __post_init__(self):
        if not self.sources or not self.native_unit:
            raise ValueError("Method source and native unit must be explicit")
        for group in (self.inputs, self.intermediates, self.equations, self.lookups, self.applicability_rules):
            for item in group:
                if not item.source_ids or not set(item.source_ids) <= self.sources.keys():
                    raise ValueError(f"Missing source link: {item}")
        for group, key in ((self.inputs, "name"), (self.intermediates, "name"), (self.applicability_rules, "rule_id")):
            names = [getattr(v, key) for v in group]
            if len(names) != len(set(names)):
                raise ValueError("Duplicate definition identifier")

    @classmethod
    def from_dict(cls, record):
        r = dict(record)
        r["sources"] = {key: SourceReference(**value) for key, value in r["sources"].items()}
        for key, kind in (("inputs", VariableDefinition), ("intermediates", VariableDefinition),
                          ("equations", EquationReference), ("lookups", LookupReference),
                          ("applicability_rules", ApplicabilityRule)):
            r[key] = tuple(kind(**{k: tuple(v) if k in ("source_ids", "basis") else v
                                  for k, v in item.items()}) for item in r[key])
        for key in ("call_chain", "gui_display_units", "unknowns"):
            r[key] = tuple(r[key])
        return cls(**r)

    def to_dict(self):
        return json.loads(json.dumps(asdict(self), allow_nan=False))


def load_method_definition(filename: str) -> MethodDefinition:
    root = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    record = json.loads((root / "data/method_registry" / filename).read_text(encoding="utf-8"))
    definition = MethodDefinition.from_dict(record["definition"])
    if record["method_id"] != definition.method_id:
        raise ValueError("Registry/definition method IDs differ")
    return definition


@dataclass(frozen=True, kw_only=True)
class NativeNumericResult:
    status: str
    expected_value: float
    actual_value: float
    absolute_error: float
    relative_error: float | None
    equal_to_printed_value: bool
    within_display_rounding_interval: bool
    half_last_printed_place: float
    internal_reference_value_observable: bool = False
    internal_accuracy_status: str = "NOT_OBSERVABLE_FROM_DISTRIBUTED_OUTPUT"


@dataclass(frozen=True, kw_only=True)
class PrintedOutputEquivalence:
    status: str
    format: str
    expected_field: str
    actual_field: str


@dataclass(frozen=True, kw_only=True)
class ValidationEvidence:
    method_id: str
    case_id: str
    reference_path: str
    reference_sha256: str
    reference_role: str
    scope: str
    native_numeric_result: NativeNumericResult
    printed_output_equivalence: PrintedOutputEquivalence

    @classmethod
    def from_dict(cls, value):
        d = dict(value)
        d["native_numeric_result"] = NativeNumericResult(**d["native_numeric_result"])
        d["printed_output_equivalence"] = PrintedOutputEquivalence(**d["printed_output_equivalence"])
        return cls(**d)

    def to_dict(self):
        return asdict(self)
