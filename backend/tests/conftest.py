"""Tests always use a disposable database and never call a paid model endpoint."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DEVSANDBOX_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="devsandbox_tests_")) / "tests.db")
os.environ["DEEPSEEK_API_KEY"] = ""
