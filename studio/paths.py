"""Where the rules live (inside the program) and where working data goes (in the user's folder)."""
import os
from pathlib import Path

PROGRAM = Path(__file__).resolve().parent.parent
RULES = PROGRAM / "rules"
# Inventory, folder plan, logs and eBird checklists: never inside the program's repository.
DATA = Path(os.environ.get("STUDIO_DATA", Path.home() / "NatviuStudio")).expanduser()
WORK = "_studio"  # per-expedition work folder, inside the destination
