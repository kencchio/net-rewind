"""Exception hierarchy for NetRewind.

Every error the tool raises on purpose derives from ``NetRewindError`` so
the CLI can catch one type and print a friendly message.
"""


class NetRewindError(Exception):
    """Base class for all errors raised by NetRewind."""


class ConfigError(NetRewindError):
    """Missing or invalid settings (.env / environment variables)."""


class ChangeFileError(NetRewindError):
    """The YAML change file is missing, malformed or fails validation."""


# --- Webex errors ------------------------------------------------------------


class WebexError(NetRewindError):
    """The Webex Teams REST API returned an error or could not be reached."""
