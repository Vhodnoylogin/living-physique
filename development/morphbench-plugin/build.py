"""Build the Living Physique Morphbench development plugin."""
from pathlib import Path
import runpy

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parent / "src/main/python/build.py"), run_name="__main__")
