"""Vercel runs this file for every request to /api/ask."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from agentzero.web import AskHandler


class handler(AskHandler):  # Vercel looks for this name
    pass
