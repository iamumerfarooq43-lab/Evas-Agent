"""
Shortcut so you can start the web API from the project folder:

    python server.py

It simply runs backend/server.py.
"""

import os
import runpy
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent / "backend"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)
runpy.run_path(str(BACKEND / "server.py"), run_name="__main__")
