"""SI/radian geometry boundaries and explicit native/display derivative units."""

import math


def length_to_m(value: float, unit: str) -> float:
    if not math.isfinite(value):
        raise ValueError("Length must be finite")
    factors = {"m": 1.0, "ft": .3048, "in": .0254, "cm": .01, "mm": .001}
    if unit not in factors:
        raise ValueError(f"Unsupported length unit {unit!r}")
    return value * factors[unit]


def angle_to_rad(value: float, unit: str) -> float:
    if not math.isfinite(value):
        raise ValueError("Angle must be finite")
    if unit == "rad":
        return value
    if unit == "deg":
        return math.radians(value)
    raise ValueError(f"Unsupported angle unit {unit!r}")


def area_to_m2(value: float, unit: str) -> float:
    """Explicit area boundary; independent of any geometry or lift method."""
    if not math.isfinite(value):
        raise ValueError("Area must be finite")
    if unit not in ("m^2", "ft^2"):
        raise ValueError(f"Unsupported area unit {unit!r}")
    return value * length_to_m(1., unit[:-2])**2


def derivative_to_per_rad(value: float, unit: str) -> float:
    if not math.isfinite(value):
        raise ValueError("Derivative must be finite")
    if unit == "per_rad":
        return value
    if unit == "per_deg":
        return value * 180 / math.pi
    raise ValueError(f"Unsupported derivative unit {unit!r}")
