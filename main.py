"""
Shortcut so you can run the terminal agent from the project folder:

    python main.py          (voice)
    python main.py --text   (type instead of speak)

It simply runs backend/main.py.
"""

import os
import runpy
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent / "backend"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)
runpy.run_path(str(BACKEND / "main.py"), run_name="__main__")
