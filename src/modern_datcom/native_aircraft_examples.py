"""The aircraft input decks offered by the Original DATCOM workbench."""
from dataclasses import dataclass
from pathlib import Path


AIRCRAFT_DIR = Path("data/native_backend/aircraft")


@dataclass(frozen=True)
class AircraftExample:
    filename: str
    title: str
    description: str


AIRCRAFT_EXAMPLES = (
    AircraftExample("cessna-172s.inp", "セスナ 172S スカイホーク",
                    "高翼の軽飛行機。海面・真対気速度180 km/h。主翼は同じ面積の単テーパー翼で近似。"),
    AircraftExample("boeing-747-100.inp", "ボーイング 747-100",
                    "後退翼の大型旅客機。高度3,000 m相当・マッハ0.35。ナセルと上部デッキの膨らみを省略。"),
)
