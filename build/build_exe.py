# -*- coding: utf-8 -*-
"""Build standalone whale.exe on Windows (embeds TinyCC from resources/tcc).

Usage:
  pip install pyinstaller
  # Put TinyCC for Windows into resources/tcc/ (tcc.exe, libtcc.dll, include/, lib/, tcc/)
  python build/build_exe.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
DIST = os.path.join(ROOT, "dist")


def main():
    sep = ";" if os.name == "nt" else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--onefile", "--name", "whale",
        "--paths", SRC,
        "--add-data", os.path.join(ROOT, "resources", "tcc") + sep + "resources/tcc",
        "--distpath", DIST,
        "--workpath", os.path.join(ROOT, "build_tmp"),
        "--specpath", os.path.join(ROOT, "build_tmp"),
        os.path.join(SRC, "whale_entry.py"),
    ]
    subprocess.check_call(cmd, cwd=ROOT)
    print("Built:", os.path.join(DIST, "whale.exe"))


if __name__ == "__main__":
    main()
