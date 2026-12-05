"""Weights at the FLTCON input boundary (CONV, datcom.f:5645–5679)."""
import math

G0 = 9.80665
LBF_N = 0.45359237 * G0
NEWTONS = {"kg": G0, "N": 1.0, "lbf": LBF_N, "lbm": LBF_N}
WEIGHT_CHOICES = (("kg（質量）", "kg"), ("N（力）", "N"),
                  ("lbf（力）", "lbf"), ("lbm（質量）", "lbm"))


def deck_force_unit(length_unit):
    return {"m": "N", "cm": "N", "ft": "lbf", "in": "lbf"}[length_unit]


def weight_value(text, source, target):
    """Preserve an omitted WT. Mass inputs represent weight at standard gravity."""
    if not text.strip():
        return ""
    try:
        number = float(text.strip().upper().replace("D", "E"))
    except ValueError as exc:
        raise ValueError("機体重量には正の数値を1つ入力してください。") from exc
    converted = number * (NEWTONS[source] / NEWTONS[target])
    if not math.isfinite(converted) or converted <= 0:
        raise ValueError("機体重量には正の有限値を入力してください。")
    return format(converted, ".15g")
