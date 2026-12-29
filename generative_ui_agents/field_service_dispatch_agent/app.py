"""Run: uvicorn app:app --reload --port 8118   (from this folder)"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # makes `a2ui_kit` importable
sys.path.insert(0, str(HERE))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit.server import create_app  # noqa: E402
from agent import FieldServiceDispatchAgent  # noqa: E402

app = create_app(FieldServiceDispatchAgent(), HERE / "static")
