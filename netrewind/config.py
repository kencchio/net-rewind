"""Load settings from a ``.env`` file and environment variables.

Secrets (device password, Webex bot token) are never hard-coded or committed:
they live in a git-ignored ``.env`` file locally and in Jenkins credentials in
CI.  Real environment variables always win over values in ``.env``.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Mapping, Optional

from dotenv import dotenv_values

from netrewind.exceptions import ConfigError

TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}


@dataclass
class DeviceSettings:
    host: str
    username: str
    password: str = field(repr=False)
    port: int = 830
    hostkey_verify: bool = False
    timeout: int = 30


@dataclass
class WebexSettings:
    token: Optional[str] = field(default=None, repr=False)
    room_id: Optional[str] = None

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.room_id)


@dataclass
class Settings:
    device: Optional[DeviceSettings]
    webex: WebexSettings
    backup_dir: Path = Path("backups")
    log_dir: Path = Path("logs")


def _merged_env(env_file: Optional[str], environ: Optional[Mapping[str, str]]) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if env_file and Path(env_file).is_file():
        values.update({k: v for k, v in dotenv_values(env_file).items() if v is not None})
    values.update(os.environ if environ is None else environ)
    return values


def _to_int(name: str, raw: str) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise ConfigError("{} must be a whole number, got {!r}".format(name, raw))


def _to_port(name: str, raw: str) -> int:
    port = _to_int(name, raw)
    if not 1 <= port <= 65535:
        raise ConfigError("{} must be between 1 and 65535, got {}".format(name, port))
    return port


def _to_bool(name: str, raw: str) -> bool:
    # A typo in a security setting must fail loudly, not silently turn it off.
    value = raw.strip().lower()
    if value in TRUE_VALUES:
        return True
    if value in FALSE_VALUES:
        return False
    raise ConfigError("{} must be true or false, got {!r}".format(name, raw))


def load_settings(env_file: Optional[str] = ".env",
                  environ: Optional[Mapping[str, str]] = None,
                  require_device: bool = True) -> Settings:
    """Build a :class:`Settings` object.

    :param env_file: path to a dotenv file (ignored if it does not exist).
    :param environ: mapping used instead of ``os.environ`` (handy in tests).
    :param require_device: raise :class:`ConfigError` if device details are missing.
    """
    env = _merged_env(env_file, environ)

    device = None
    host = env.get("NETCONF_HOST", "").strip()
    username = env.get("NETCONF_USERNAME", "").strip()
    password = env.get("NETCONF_PASSWORD", "")
    missing = [name for name, value in (("NETCONF_HOST", host),
                                        ("NETCONF_USERNAME", username),
                                        ("NETCONF_PASSWORD", password)) if not value]
    if not missing:
        device = DeviceSettings(
            host=host,
            username=username,
            password=password,
            port=_to_port("NETCONF_PORT", env.get("NETCONF_PORT", "830")),
            hostkey_verify=_to_bool("NETCONF_HOSTKEY_VERIFY",
                                    env.get("NETCONF_HOSTKEY_VERIFY") or "false"),
            timeout=_to_int("NETCONF_TIMEOUT", env.get("NETCONF_TIMEOUT", "30")),
        )
    elif require_device:
        raise ConfigError("Missing device settings: {}. Copy .env.example to .env and fill "
                          "them in.".format(", ".join(missing)))

    webex = WebexSettings(
        token=env.get("WEBEX_BOT_TOKEN") or None,
        room_id=env.get("WEBEX_ROOM_ID") or None,
    )
    return Settings(
        device=device,
        webex=webex,
        backup_dir=Path(env.get("NETREWIND_BACKUP_DIR", "backups")),
        log_dir=Path(env.get("NETREWIND_LOG_DIR", "logs")),
    )
