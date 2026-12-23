"""Counts the rows of a file."""
import argparse
import json

parser = argparse.ArgumentParser()
parser.add_argument("file")
parser.add_argument("--as", dest="form", choices=["csv", "json"], default="csv")
told = parser.parse_args()
with open(told.file, encoding="utf-8") as stream:
    rows = sum(1 for _ in stream)
print(json.dumps({"name": told.file, "rows": rows}) if told.form == "json" else f"name,rows\n{told.file},{rows}")
with open("rows.log", "w", encoding="utf-8") as log:
    log.write(f"finished {rows}\n")
