"""Errors that callers can act on. The API turns them into HTTP answers."""


class NotFoundError(Exception):
    """It does not exist, or belongs to another team."""


class ConflictError(Exception):
    """The request does not fit the current state."""


class DeniedError(Exception):
    """The email, password or link is wrong or has expired."""


class SlowDownError(Exception):
    """Too many attempts."""
