"""The engine from Hive Mind (see NOTICE.md)."""
import sys
from pathlib import Path

# Where settings, logs and pictures go: next to RoboMacro.exe, or in the project folder when run from source. (The exe
# unpacks the code to a temporary folder that is deleted when it closes.)
HOME = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
