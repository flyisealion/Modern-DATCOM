"""Strict structural and numeric comparison, with both error measures."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math

from .parser import ReferenceOutput, semantic_data


@dataclass
class Comparison:
    absolute_tolerance: float
    relative_tolerance: float
    numeric: list[dict] = field(default_factory=list)
    structural: list[dict] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return bool(self.numeric) and not self.structural and all(x["passed"] for x in self.numeric)

    def to_dict(self) -> dict:
        return {**asdict(self), "passed": self.passed, "numeric_count": len(self.numeric),
                "failed_numeric_count": sum(not x["passed"] for x in self.numeric),
                "structural_count": len(self.structural)}


def compare_outputs(actual: ReferenceOutput | dict, expected: ReferenceOutput | dict,
                    *, atol: float = 0.0, rtol: float = 0.0) -> Comparison:
    if any(not math.isfinite(t) or t < 0 for t in (atol, rtol)):
        raise ValueError("Tolerances must be finite and nonnegative")
    report = Comparison(atol, rtol)

    def mismatch(path, a, e):
        report.structural.append({"path": path, "actual": a, "expected": e})

    def visit(a, e, path):
        if isinstance(e, dict) and isinstance(a, dict):
            if "status" in e and "value" in e:
                if a.get("status") != e["status"]:
                    mismatch(path + ".status", a.get("status"), e["status"])
                elif e["status"] == "value":
                    av, ev = a.get("value"), e["value"]
                    if not isinstance(av, (int, float)) or not math.isfinite(av) or not isinstance(ev, (int, float)) or not math.isfinite(ev):
                        mismatch(path, a, e)
                        return
                    error = abs(av - ev)
                    relative = error / abs(ev) if ev != 0 else None
                    identity = path.endswith(".values.ALPHA") or ".context.flight." in path
                    report.numeric.append({"path": path, "actual": av, "expected": ev,
                                           "absolute_error": error, "relative_error": relative,
                                           "passed": error == 0 if identity else error <= atol + rtol * abs(ev)})
                elif e["status"] == "nonfinite":
                    mismatch(path, a, e)  # matching NaNs never constitute validation
                return
            for key in sorted(a.keys() | e.keys()):
                if key not in a or key not in e:
                    mismatch(path + "." + key, a.get(key), e.get(key))
                else:
                    visit(a[key], e[key], path + "." + key)
        elif isinstance(e, list) and isinstance(a, list):
            if len(a) != len(e):
                mismatch(path + ".length", len(a), len(e))
            for i, (av, ev) in enumerate(zip(a, e)):
                visit(av, ev, f"{path}[{i}]")
        elif type(a) is not type(e) or a != e:
            mismatch(path, a, e)

    visit(semantic_data(actual), semantic_data(expected), "reference")
    if not report.numeric:
        mismatch("reference.numeric_count", 0, "at least one numeric comparison")
    return report
