"""Run setup for this template or another project."""
from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    workspace = Path(__file__).resolve().parent / ".ai-harness"
    sys.path.insert(0, str(workspace))
    runpy.run_path(str(workspace / "init.py"), run_name="__main__")
