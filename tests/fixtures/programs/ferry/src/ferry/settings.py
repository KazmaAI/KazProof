import json
import os

DEFAULTS = {"region": "north", "cache_minutes": 15, "seats": 120}


def read(path):
    values = dict(DEFAULTS)
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as file:
            values.update(json.load(file))
    return values
