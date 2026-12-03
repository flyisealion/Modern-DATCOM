"""REAL literals safe for Original TOREAL and RVALUE input routines."""
import math


def real_literal(value):
    value=float(value)
    if not math.isfinite(value) or abs(value)>float.fromhex('0x1.fffffep+127') or (value and abs(value)<float.fromhex('0x1p-149')):
        raise ValueError('Original DATCOMのREAL入力で表現できる範囲を超えています。')
    # TOREAL INTEGER digit accumulators; RVALUE rejects E+00 and counts exponent
    # digits in MULT too. At most eight significant digits, seven for |exp|>9.
    mantissa,exponent=format(value,'.7E').split('E');exponent=int(exponent)
    if abs(exponent)>9:mantissa=format(value,'.6E').split('E')[0]
    return mantissa if exponent==0 else f'{mantissa}E{exponent:+d}'
