"""Confirmed straight-tapered planform subset of DATCOM / WTGEOM.

See docs/methods/STRAIGHT_TAPERED_GEOMETRY.md for the three-source audit.
No aircraft aerodynamic coefficients or reference overrides are inferred here.
"""

from dataclasses import asdict
import math

from .models import (
    AerodynamicResult, Applicability, Availability, CalculationMode, CalculationTrace,
    HorizontalTail, IntermediateValue, SourceReference, VerificationStatus, Warning, Wing,
)


METHOD_ID = "datcom.geometry.straight_tapered"
SOURCES = (
    SourceReference(document="AFWAL-TR-83-3048", section="2.2.2", page="2.2.2-3", pdf_page=237,
                    equation="unnumbered straight-tapered planform equations",
                    path="references/primary/AFWAL-TR-83-3048_USAF_DATCOM_CORRECTED.pdf.pdf",
                    evidence_status="page_image_verified"),
    SourceReference(document="Digital DATCOM Volume II", section="3.1", page="37, 39, 41", pdf_page=45,
                    figure_table="Figures 2, 4, 5 (geometry nomenclature)",
                    path="references/primary/AFFDL-TR-79-3032_Vol2_Implementation_ADA086558.pdf.pdf",
                    evidence_status="page_images_verified"),
    SourceReference(document="Supplied Digital DATCOM FORTRAN (PDAS-maintained)",
                    fortran_routine="WTGEOM", source_line=49303,
                    path="references/digital_datcom/datcom.f", evidence_status="straight_tapered_branch_verified"),
)
OUTPUTS = {
    "taper_ratio": ("1", "lambda = ct / cr", "A(118)"),
    "theoretical_area": ("m^2", "S = (cr + ct) * s", "A(4)"),
    "exposed_area": ("m^2", "Se = (cr_exposed + ct) * se", "A(3)"),
    "theoretical_aspect_ratio": ("1", "AR = 4 * s^2 / S", "A(120)"),
    "exposed_aspect_ratio": ("1", "ARe = 4 * se^2 / Se", "A(7)"),
    "theoretical_mac": ("m", "MAC = 2*cr*(1+lambda+lambda^2)/(3*(1+lambda))", "A(122)"),
    "exposed_mac": ("m", "MACe = 2*cr_exposed*(1+lambda_exposed+lambda_exposed^2)/(3*(1+lambda_exposed))", "A(16)"),
}


def subsonic_beta(mach: float) -> float:
    """M01O01 B2, subsonic subset of F21533; never use supersonic abs fallback."""
    if not math.isfinite(mach) or not 0 <= mach < 1:
        raise ValueError('Subsonic beta requires finite 0<=Mach<1')
    return math.sqrt(1-mach*mach)


def straight_tapered_geometry(surface: Wing | HorizontalTail) -> dict[str, AerodynamicResult]:
    inputs = asdict(surface)
    reason = None
    if not isinstance(surface, (Wing, HorizontalTail)):
        reason = "Only symmetric straight-tapered Wing and HorizontalTail geometry is implemented."
    elif surface.tip_chord_m > surface.root_chord_m:
        reason = "Inverse taper is outside the implemented subset (a product restriction, not a DATCOM empirical limit)."
    values = {}
    intermediates = ()
    if reason is None:
        cr, ct = surface.root_chord_m, surface.tip_chord_m
        s, se = surface.semispan_m, surface.exposed_semispan_m
        taper = ct / cr
        eta = se / s
        exposed_root = cr * (taper + (1 - taper) * eta)
        exposed_taper = ct / exposed_root
        area = (cr + ct) * s
        exposed_area = (exposed_root + ct) * se
        values = {
            "taper_ratio": taper,
            "theoretical_area": area,
            "exposed_area": exposed_area,
            "theoretical_aspect_ratio": 4 * s * s / area,
            "exposed_aspect_ratio": 4 * se * se / exposed_area,
            "theoretical_mac": 2 * cr * (1 + taper + taper * taper) / (3 * (1 + taper)),
            "exposed_mac": 2 * exposed_root * (1 + exposed_taper + exposed_taper * exposed_taper) / (3 * (1 + exposed_taper)),
        }
        if not all(math.isfinite(v) for v in values.values()):
            reason = "Geometry arithmetic exceeded the finite numeric range."
        else:
            base = (
                IntermediateValue(name="eta_exposed", value=eta, units="1", definition="Exposed semispan / total semispan",
                                  expression="se / s", substitution=f"{se} / {s}", source=SOURCES[2]),
                IntermediateValue(name="cr_exposed", value=exposed_root, units="m", definition="Root chord at body intersection",
                                  expression="cr * (lambda + (1-lambda)*eta_exposed)",
                                  substitution=f"{cr} * ({taper} + (1-{taper})*{eta})", source=SOURCES[2]),
                IntermediateValue(name="lambda_exposed", value=exposed_taper, units="1", definition="Exposed taper ratio",
                                  expression="ct / cr_exposed", substitution=f"{ct} / {exposed_root}", source=SOURCES[2]),
            )
            substitutions = {
                "taper_ratio": f"{ct} / {cr}",
                "theoretical_area": f"({cr} + {ct}) * {s}",
                "exposed_area": f"({exposed_root} + {ct}) * {se}",
                "theoretical_aspect_ratio": f"4 * {s}^2 / {area}",
                "exposed_aspect_ratio": f"4 * {se}^2 / {exposed_area}",
                "theoretical_mac": f"2*{cr}*(1+{taper}+{taper}^2)/(3*(1+{taper}))",
                "exposed_mac": f"2*{exposed_root}*(1+{exposed_taper}+{exposed_taper}^2)/(3*(1+{exposed_taper}))",
            }
            intermediates = base + tuple(IntermediateValue(
                name=name, value=value, units=OUTPUTS[name][0], definition=OUTPUTS[name][2],
                expression=OUTPUTS[name][1], substitution=substitutions[name], source=SOURCES[0],
            ) for name, value in values.items())
    results = {}
    for name, (units, expression, location) in OUTPUTS.items():
        trace = CalculationTrace(
            method_id=METHOD_ID, algorithm_id=f"WTGEOM/straight_tapered/{location}", mode=CalculationMode.BASELINE,
            user_inputs=inputs, derived_inputs={"planform": "symmetric straight tapered"},
            intermediate_values=intermediates, component_contributions={}, sources=SOURCES,
            applicability=Applicability(status="unsupported_configuration" if reason else "applicable",
                                        conditions=("Symmetric straight-tapered wing or horizontal tail",
                                                    "0 <= tip chord / root chord <= 1 (implemented subset)",
                                                    "0 < exposed semispan <= total semispan"),
                                        evaluated_inputs=inputs),
            warnings=(Warning(code="GEOMETRY_UNAVAILABLE", message=reason),) if reason else (),
            verification_status=VerificationStatus.UNVERIFIED if reason else VerificationStatus.EXPECTED_OUTPUT_VERIFIED,
            verification_cases=() if reason else ("windows/ex2 case 1 A-array dump", "linux/ex2 case 1 A-array dump"),
            verification_report="docs/methods/STRAIGHT_TAPERED_GEOMETRY.md",
        )
        results[name] = AerodynamicResult(
            quantity=name, value=None if reason else values[name], units=units,
            coefficient_convention="geometric property; no coefficient normalization; OPTINS overrides remain independent",
            coordinate_convention="planform projection; semispans measured centerline-to-tip / body-intersection-to-tip",
            availability=Availability.NOT_AVAILABLE if reason else Availability.AVAILABLE, reason=reason, trace=trace,
        )
    return results
