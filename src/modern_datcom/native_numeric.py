"""REAL literals safe for Original TOREAL and RVALUE input routines."""
import math
import re
from decimal import Decimal


_NUMBER = re.compile(r'(?P<repeat>[0-9]+\*)?(?P<base>[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))'
                     r'(?:[DEde](?P<power>[+-]?[0-9]+))?')


def decimal_literal(token):
    """Format a complete REAL token for RVALUE, preserving authored decimal digits."""
    match = _NUMBER.fullmatch(token)
    if not match:
        return token
    base = match['base']
    power = match['power']
    suffix = 'E' + power if power and power.lstrip('+-0') else ''
    if '.' not in base:
        base += '.0'
        # TOREAL reads the integral part into a signed 32-bit INTEGER.
        if abs(int(match['base'])) > 2147483647:
            exact = Decimal(base + suffix)
            base = real_literal(float(exact))
            if Decimal(base) != exact:
                raise ValueError('大きな整数を原版で正確に読めません。有効桁数を確認し、指数表記で入力してください。')
            suffix = ''
    return (match['repeat'] or '') + base + suffix


def real_literal(value):
    value=float(value)
    if not math.isfinite(value) or abs(value)>float.fromhex('0x1.fffffep+127') or (value and abs(value)<float.fromhex('0x1p-149')):
        raise ValueError('Original DATCOMのREAL入力で表現できる範囲を超えています。')
    # TOREAL INTEGER digit accumulators; RVALUE rejects E+00 and counts exponent
    # digits in MULT too. At most eight significant digits, seven for |exp|>9.
    mantissa,exponent=format(value,'.7E').split('E');exponent=int(exponent)
    if abs(exponent)>9:mantissa=format(value,'.6E').split('E')[0]
    return mantissa if exponent==0 else f'{mantissa}E{exponent:+d}'
