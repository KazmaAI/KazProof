"""Puts the files of the second release in the place of the first ones. The Arabic pages are not among them, as somebody forgot them."""
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
shutil.copytree(HERE / "release-2", HERE, dirs_exist_ok=True)
