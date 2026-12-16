"""Install the requested local worker in its own optional uv environment."""

import argparse
import os
import subprocess
import sys

from backend.experiment_tools import interpreter

PACKAGES = {
    "ocr": ["rapidocr==3.10.1", "onnxruntime==1.32.0"],
    "origin": ["originpro==1.1.15", "originext==1.2.6"],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", choices=PACKAGES)
    tool = parser.parse_args().tool
    if tool == "origin" and os.name != "nt":
        parser.error("Origin automation requires Windows and a licensed Origin installation.")
    python = interpreter(tool)
    folder = python.parents[1]
    if not python.is_file():
        if folder.exists():
            parser.error(f"Please check the existing folder {folder}. No files were replaced.")
        subprocess.run(["uv", "venv", "--python", sys.executable, str(folder)], check=True)
    if not (folder / "pyvenv.cfg").is_file() or not python.is_file():
        parser.error("Invalid worker environment.")
    subprocess.run(["uv", "pip", "install", "--python", str(python), *PACKAGES[tool]], check=True)
    subprocess.run(["uv", "pip", "check", "--python", str(python)], check=True)


if __name__ == "__main__":
    main()
