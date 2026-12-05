"""The aircraft input decks offered by the Original DATCOM workbench."""
from dataclasses import dataclass
from pathlib import Path


AIRCRAFT_DIR = Path("data/native_backend/aircraft")


@dataclass(frozen=True)
class AircraftExample:
    filename: str
    title: str


AIRCRAFT_EXAMPLES = (
    AircraftExample("CH650.mdair", "CH650"),
    AircraftExample("Me262A1a.mdair", "Me262A1a"),
)
