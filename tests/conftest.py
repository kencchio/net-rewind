"""Shared fixtures: a fake IOS XE device and a NetconfClient connected to it."""

import pytest

from netrewind.config import DeviceSettings
from netrewind.mock_device import MockDevice
from netrewind.netconf_client import NetconfClient


@pytest.fixture
def device():
    return MockDevice()


@pytest.fixture
def device_settings():
    return DeviceSettings(host="mock-cat8kv", username="cisco", password="cisco123!")


@pytest.fixture
def client(device, device_settings):
    with NetconfClient(device_settings, manager_factory=device.connect,
                       sleep=lambda _: None) as c:
        yield c
