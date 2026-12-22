"""Expected failures. Each carries the documented process exit code of the interfaces."""
from __future__ import annotations


class KazProofError(ValueError):
    """Base for every expected failure. The message tells the operator what to change."""

    exit_code = 2


class InvalidInput(KazProofError):
    """Supplied data, arguments or configuration break a documented contract."""


class UnsupportedSchema(InvalidInput):
    """The data declares a major version this release cannot interpret."""


class NotFound(InvalidInput):
    """A named record, revision or member does not exist in the selected workspace."""


class NotPermitted(KazProofError):
    """The operation needs a permission that the operator has not granted."""


class Conflict(KazProofError):
    """Another writer or a contradictory record prevents a safe change."""


class IntegrityError(KazProofError):
    """Stored or supplied bytes no longer match their recorded digest or invariant."""


class Incomplete(KazProofError):
    """Work stopped before every required input was evaluated."""

    exit_code = 3


class Cancelled(Incomplete):
    """The operator stopped the run at a safe boundary."""

    exit_code = 130
