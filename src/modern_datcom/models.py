"""GUI-independent contracts: SI geometry/radian angles, explicit derivative units.

Legacy station coordinates are named explicitly and are not body-axis vectors.
No aerodynamic equations are implemented by these models.
Native DATCOM derivatives may retain 1/degree with a separate display conversion.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import json
import math
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from .provenance import MethodDefinition, ValidationEvidence


class CalculationMode(str, Enum):
    BASELINE = "Baseline DATCOM"
    MODIFIED = "Modified DATCOM"
    USER_DATA = "User supplied data"


class Availability(str, Enum):
    AVAILABLE = "Available"
    NOT_AVAILABLE = "NotAvailable"


class VerificationStatus(str, Enum):
    UNVERIFIED = "unverified"
    REFERENCE_DATA_ONLY = "reference_data_only"
    UNIT_TESTED = "unit_tested"
    EXPECTED_OUTPUT_VERIFIED = "expected_output_verified"
    ORACLE_VERIFIED = "oracle_verified"
    PRINTED_OUTPUT_VERIFIED = "printed_output_verified_internal_accuracy_unobserved"


def _finite(name: str, value: float, *, positive: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if positive and value <= 0:
        raise ValueError(f"{name} must be positive")


@dataclass(frozen=True, kw_only=True)
class SourceReference:
    document: str
    section: str | None = None
    page: str | None = None
    pdf_page: int | None = None
    equation: str | None = None
    figure_table: str | None = None
    fortran_routine: str | None = None
    path: str | None = None
    source_sha256: str | None = None
    source_line: int | None = None
    evidence_status: str = "unverified"


@dataclass(frozen=True, kw_only=True)
class Warning:
    code: str
    message: str
    severity: str = "warning"
    source: SourceReference | None = None


@dataclass(frozen=True, kw_only=True)
class Applicability:
    status: str  # unknown, applicable, outside_domain, unsupported_configuration
    conditions: tuple[str, ...]
    evaluated_inputs: dict[str, Any] = field(default_factory=dict)
    extrapolation_enabled: bool = False

    def __post_init__(self):
        if self.status not in {"unknown", "applicable", "outside_domain", "unsupported_configuration"}:
            raise ValueError("Invalid applicability status")


@dataclass(frozen=True, kw_only=True)
class IntermediateValue:
    name: str
    value: float | None
    units: str
    definition: str
    expression: str | None = None
    substitution: str | None = None
    source: SourceReference | None = None

    def __post_init__(self):
        if self.value is not None:
            _finite(self.name, self.value)


@dataclass(frozen=True, kw_only=True)
class CalculationTrace:
    method_id: str
    algorithm_id: str | None
    mode: CalculationMode
    user_inputs: dict[str, Any]
    derived_inputs: dict[str, Any]
    intermediate_values: tuple[IntermediateValue, ...]
    component_contributions: dict[str, AerodynamicResult]
    sources: tuple[SourceReference, ...]
    applicability: Applicability
    warnings: tuple[Warning, ...]
    verification_status: VerificationStatus
    verification_cases: tuple[str, ...] = ()
    verification_report: str | None = None
    method_definition: MethodDefinition | None = None
    validation_evidence: tuple[ValidationEvidence, ...] = ()


@dataclass(frozen=True, kw_only=True)
class AerodynamicResult:
    quantity: str
    value: float | None
    units: str
    coefficient_convention: str
    coordinate_convention: str
    availability: Availability
    reason: str | None
    trace: CalculationTrace

    def __post_init__(self):
        if self.availability == Availability.AVAILABLE:
            if self.value is None:
                raise ValueError("Available results require a numeric value")
            _finite(self.quantity, self.value)
        elif self.value is not None or not self.reason:
            raise ValueError("NotAvailable results require value=None and an explicit reason")
        if not self.units or not self.coefficient_convention or not self.coordinate_convention:
            raise ValueError("Units, coefficient convention and coordinate convention are required")
        if not isinstance(self.trace, CalculationTrace):
            raise TypeError("Every result must contain a CalculationTrace")

    def to_dict(self) -> dict:
        # Reject nonfinite inputs/intermediates nested anywhere in a trace.
        return json.loads(json.dumps(asdict(self), allow_nan=False))


@dataclass(frozen=True, kw_only=True)
class ReferenceGeometry:
    area_m2: float
    longitudinal_length_m: float
    lateral_length_m: float
    moment_reference_x_station_m: float
    moment_reference_z_station_m: float

    def __post_init__(self):
        for name in ("area_m2", "longitudinal_length_m", "lateral_length_m"):
            _finite(name, getattr(self, name), positive=True)
        for name in ("moment_reference_x_station_m", "moment_reference_z_station_m"):
            _finite(name, getattr(self, name))


@dataclass(frozen=True, kw_only=True)
class LiftingSurface:
    name: str
    root_chord_m: float
    tip_chord_m: float
    semispan_m: float
    exposed_semispan_m: float
    x_station_m: float
    z_station_m: float
    sweep_rad: float
    sweep_chord_fraction: float
    incidence_rad: float
    dihedral_rad: float
    twist_rad: float
    airfoil_id: str | None = None

    def __post_init__(self):
        for name in ("root_chord_m", "semispan_m", "exposed_semispan_m"):
            _finite(name, getattr(self, name), positive=True)
        _finite("tip_chord_m", self.tip_chord_m)
        if self.tip_chord_m < 0 or self.exposed_semispan_m > self.semispan_m:
            raise ValueError("Tip chord must be nonnegative; exposed semispan cannot exceed semispan")
        for name in ("x_station_m", "z_station_m", "sweep_rad", "sweep_chord_fraction", "incidence_rad", "dihedral_rad", "twist_rad"):
            _finite(name, getattr(self, name))
        if not 0 <= self.sweep_chord_fraction <= 1:
            raise ValueError("Sweep reference chord fraction must be between zero and one")


@dataclass(frozen=True, kw_only=True)
class Wing(LiftingSurface):
    pass


@dataclass(frozen=True, kw_only=True)
class HorizontalTail(LiftingSurface):
    pass


@dataclass(frozen=True, kw_only=True)
class VerticalTail(LiftingSurface):
    """semispan fields mean fin height; never silently double a vertical tail."""

    extends_above_body: bool


@dataclass(frozen=True, kw_only=True)
class Fuselage:
    name: str
    x_stations_m: tuple[float, ...]
    half_widths_m: tuple[float, ...]
    cross_section_areas_m2: tuple[float, ...]
    perimeters_m: tuple[float, ...]
    upper_z_stations_m: tuple[float, ...] | None = None
    lower_z_stations_m: tuple[float, ...] | None = None

    def __post_init__(self):
        count = len(self.x_stations_m)
        if count < 2:
            raise ValueError("Fuselage requires at least two stations")
        for name in ("x_stations_m", "half_widths_m", "cross_section_areas_m2", "perimeters_m", "upper_z_stations_m", "lower_z_stations_m"):
            values = getattr(self, name)
            if values is None:
                continue
            if len(values) != count:
                raise ValueError(f"{name} must match the station count")
            for value in values:
                _finite(name, value)
                if name in {"half_widths_m", "cross_section_areas_m2", "perimeters_m"} and value < 0:
                    raise ValueError(f"{name} cannot contain negative values")
        if any(b <= a for a, b in zip(self.x_stations_m, self.x_stations_m[1:])):
            raise ValueError("Fuselage stations must be strictly increasing")
        if (self.upper_z_stations_m is None) != (self.lower_z_stations_m is None):
            raise ValueError("Upper/lower body coordinates must be supplied together")


@dataclass(frozen=True, kw_only=True)
class ControlSurface:
    name: str
    kind: str  # elevator, aileron, rudder, flap
    parent_surface: str
    inboard_station_m: float
    outboard_station_m: float
    inboard_chord_m: float
    outboard_chord_m: float
    deflection_rad: float
    deflection_convention: str

    def __post_init__(self):
        if self.kind not in {"elevator", "aileron", "rudder", "flap"}:
            raise ValueError("Unknown control type")
        for name in ("inboard_station_m", "outboard_station_m", "deflection_rad"):
            _finite(name, getattr(self, name))
        for name in ("inboard_chord_m", "outboard_chord_m"):
            _finite(name, getattr(self, name), positive=True)
        if self.inboard_station_m < 0 or self.outboard_station_m <= self.inboard_station_m:
            raise ValueError("Invalid control span stations")
        if not self.deflection_convention:
            raise ValueError("A control deflection sign convention is required")


@dataclass(frozen=True, kw_only=True)
class FlightCondition:
    alpha_rad: tuple[float, ...]
    beta_rad: float
    altitude_m: float | None = None
    speed_m_s: float | None = None
    mach: float | None = None
    reynolds_per_m: float | None = None
    temperature_k: float | None = None
    pressure_pa: float | None = None

    def __post_init__(self):
        if not self.alpha_rad:
            raise ValueError("At least one angle of attack is required")
        for value in self.alpha_rad:
            _finite("alpha_rad", value)
        _finite("beta_rad", self.beta_rad)
        if self.speed_m_s is None and self.mach is None:
            raise ValueError("Specify speed or Mach; neither is inferred by the model")
        for name in ("altitude_m", "speed_m_s", "mach", "reynolds_per_m", "temperature_k", "pressure_pa"):
            value = getattr(self, name)
            if value is not None:
                _finite(name, value, positive=name != "altitude_m")


@dataclass(frozen=True, kw_only=True)
class Aircraft:
    name: str
    wing: Wing
    fuselage: Fuselage
    horizontal_tail: HorizontalTail
    vertical_tail: VerticalTail
    reference_geometry: ReferenceGeometry
    controls: tuple[ControlSurface, ...] = ()
    mode: CalculationMode = CalculationMode.BASELINE

    def __post_init__(self):
        surfaces = [self.wing.name, self.horizontal_tail.name, self.vertical_tail.name]
        if len(set(surfaces)) != 3:
            raise ValueError("Lifting-surface names must be unique")
        if any(control.parent_surface not in surfaces for control in self.controls):
            raise ValueError("Control references an unknown lifting surface")
