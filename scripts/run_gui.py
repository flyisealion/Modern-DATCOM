from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from modern_datcom.gui.original_app import main

raise SystemExit(main())
