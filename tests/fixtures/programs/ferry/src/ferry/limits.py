"""Limits of a fictional timetable service."""
import argparse

SMALLEST, LARGEST = 1, 48
REGIONS = ["north", "south", "islands"]


def hours(text):
    value = int(text)
    if not SMALLEST <= value <= LARGEST:
        raise argparse.ArgumentTypeError(f"must be between {SMALLEST} and {LARGEST}")
    return value
