"""Expected failures whose messages may be presented to a user."""


class RequestError(ValueError):
    """The requested operation or input is invalid."""


class Conflict(RequestError):
    """The target state changed or prevents the requested operation."""


class SessionMissing(RequestError):
    """A previously selected session is no longer available."""
