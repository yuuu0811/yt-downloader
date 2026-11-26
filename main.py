"""Launcher for running from source and the entry script for packaging.

    .venv\\Scripts\\python.exe main.py
"""

import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent / "src"
if SRC.is_dir() and str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ytdownloader.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
