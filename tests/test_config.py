import pytest

from netrewind.config import load_settings
from netrewind.exceptions import ConfigError

DEVICE_ENV = {"NETCONF_HOST": "10.0.0.1", "NETCONF_USERNAME": "cisco",
              "NETCONF_PASSWORD": "secret"}


def test_loads_device_settings_with_defaults():
    settings = load_settings(env_file=None, environ=DEVICE_ENV)
    assert settings.device.host == "10.0.0.1"
    assert settings.device.port == 830
    assert settings.device.hostkey_verify is False
    assert settings.webex.enabled is False


def test_password_is_not_shown_in_repr():
    settings = load_settings(env_file=None, environ=DEVICE_ENV)
    assert "secret" not in repr(settings.device)


def test_missing_device_settings_raise_helpful_error():
    with pytest.raises(ConfigError, match="NETCONF_HOST"):
        load_settings(env_file=None, environ={})


def test_device_optional_when_not_required():
    settings = load_settings(env_file=None, environ={}, require_device=False)
    assert settings.device is None


def test_bad_port_is_rejected():
    with pytest.raises(ConfigError, match="NETCONF_PORT"):
        load_settings(env_file=None, environ=dict(DEVICE_ENV, NETCONF_PORT="eight"))


def test_env_file_is_read_and_environment_wins(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("NETCONF_HOST=1.1.1.1\nNETCONF_USERNAME=a\nNETCONF_PASSWORD=b\n"
                        "WEBEX_BOT_TOKEN=tok\nWEBEX_ROOM_ID=room\n")
    settings = load_settings(env_file=str(env_file), environ={"NETCONF_HOST": "2.2.2.2"})
    assert settings.device.host == "2.2.2.2"
    assert settings.webex.enabled is True


def test_hostkey_verify_flag_parsing():
    settings = load_settings(env_file=None,
                             environ=dict(DEVICE_ENV, NETCONF_HOSTKEY_VERIFY="TRUE"))
    assert settings.device.hostkey_verify is True
