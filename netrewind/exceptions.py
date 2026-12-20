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


# --- NETCONF / device errors -------------------------------------------------


class DeviceConnectionError(NetRewindError):
    """Could not open (or keep) a NETCONF session with the device."""


class DeviceLockError(NetRewindError):
    """The running datastore is locked by another session."""


class ChangeRejectedError(NetRewindError):
    """The device answered an <edit-config> with an <rpc-error>."""

    def __init__(self, message, error_tag=None, error_path=None):
        super().__init__(message)
        self.error_tag = error_tag
        self.error_path = error_path


class RollbackError(NetRewindError):
    """Restoring the original configuration failed - manual action needed."""


# --- Webex errors ------------------------------------------------------------


class WebexError(NetRewindError):
    """The Webex Teams REST API returned an error or could not be reached."""
