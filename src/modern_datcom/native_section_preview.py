"""Read normalized AIRFOL coordinates from an isolated bundled-engine PART run."""
from functools import lru_cache
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from .native_backend import NativeEngine, NativeRunRequest, run_native
from .native_preview import naca_card


@lru_cache(maxsize=128)
def section_coordinates(root: Path, code: str):
    # The section table depends only on the NACA card. This single-wing deck
    # supplies the surrounding case required by the executive to reach AIRFOL.
    card = naca_card("W", code)
    deck = f"""PART
 $FLTCON NMACH=1., MACH(1)=0.6, NALPHA=3.,
  ALSCHD(1)=0.,2.,4., RNNUB(1)=4260000.$
 $SYNTHS XCG=2.6, XW=1.7, ZW=0., ALIW=0.$
 $OPTINS SREF=2.25, CBARR=.822, BLREF=3.$
 $WGPLNF CHRDR=1.16, CHRDTP=.346, SSPN=1.5, SSPNE=1.29,
  SAVSI=45., CHSTAT=.25, TYPE=1.$
{card}
NEXT CASE
"""
    request = NativeRunRequest(deck.encode("ascii"), NativeEngine.bundled(root), 5., "section.inp")
    with TemporaryDirectory(prefix="datcom-section-") as directory:
        run = run_native(request, Path(directory))
        if not run.successful:
            raise ValueError("翼型座標の取得に失敗しました")
        lines = run.output.raw_lines
        for i, line in enumerate(lines):
            if "UPPER ABSCISSA" in line and "LOWER ORDINATE" in line:
                rows = []
                for row in lines[i+1:]:
                    fields = row.split()
                    if len(fields) != 7:
                        break
                    xu, zu, xl, zl, x = map(float, fields[:5])
                    if not all(map(isfinite, (xu, zu, xl, zl, x))):
                        break
                    rows.append((xu, zu, xl, zl))
                    if x == 1. and len(rows) >= 3:
                        return tuple(rows)
                break
    raise ValueError("完全な翼型座標表を取得できませんでした")
