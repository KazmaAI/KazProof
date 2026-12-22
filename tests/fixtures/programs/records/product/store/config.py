import tomllib
from pathlib import Path


def load():
    return tomllib.loads(Path(__file__).with_name("settings.toml").read_text())
