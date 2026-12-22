"""Defaults that several commands share."""
FORMATS = ("csv", "json")
MAX_ROWS = 1000
KEEP = {"basic": 14, "team": 90}


def days_for(plan):
    return KEEP[plan]
