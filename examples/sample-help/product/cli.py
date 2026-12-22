"""Command line of the fictional product."""


def export(days: int, target: str) -> int:
    """Write the records of the last days to a file."""
    first = today() - days
    return write(target, [r for r in records() if r.day >= first])
