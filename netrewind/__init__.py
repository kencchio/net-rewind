"""NetRewind - Ctrl+Z for your network.

Automated Network Change Rollback Tool.

Backs up a Cisco IOS XE device's running-config over NETCONF, applies up to
three proposed configuration changes, verifies them, and automatically rolls
the device back to its original state if anything fails.  Every incident is
logged to a Webex Teams room.
"""

__version__ = "1.0.0"
