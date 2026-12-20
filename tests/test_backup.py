import json
from unittest.mock import MagicMock

import pytest

from netrewind.backup import NATIVE_FILTER, load_backup, take_backup
from netrewind.config import DeviceSettings
from netrewind.xmlutil import parse

DATA = """<data xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">
  <native xmlns="http://cisco.com/ns/yang/Cisco-IOS-XE-native">
    <hostname>Cat8000V</hostname>
    <banner><motd><banner>hello</banner></motd></banner>
  </native>
</data>"""


@pytest.fixture
def client():
    fake = MagicMock()
    fake.settings = DeviceSettings(host="10.10.20.48", username="u", password="p")
    fake.get_config.return_value = parse(DATA)
    return fake


def test_backup_written_with_checksum_and_metadata(client, tmp_path):
    snap = take_backup(client, tmp_path, label="CR-1")
    client.get_config.assert_called_once_with(filter_xml=NATIVE_FILTER)
    assert snap.path.exists() and snap.path.name.startswith("10.10.20.48_")
    assert snap.path.name.endswith("_CR-1.xml")
    meta = json.loads(snap.path.with_suffix(".json").read_text())
    assert meta["sha256"] == snap.sha256 and meta["hostname"] == "Cat8000V"


def test_find_returns_section_or_none(client, tmp_path):
    snap = take_backup(client, tmp_path)
    assert snap.find("n:native/n:banner/n:motd/n:banner").text == "hello"
    assert snap.find("n:native/n:interface") is None


def test_load_backup_round_trip(client, tmp_path):
    snap = take_backup(client, tmp_path)
    loaded = load_backup(snap.path)
    assert loaded.hostname == "Cat8000V" and loaded.sha256 == snap.sha256


def test_tampered_backup_is_detected(client, tmp_path):
    snap = take_backup(client, tmp_path)
    snap.path.write_text(snap.path.read_text().replace("hello", "evil"))
    with pytest.raises(ValueError, match="checksum"):
        load_backup(snap.path)
