"""Running-config snapshots taken over NETCONF before any change.

The backup is the single source of truth for rollback: every section the tool
restores is cut out of this snapshot, and every rollback is verified against
it.  It is also saved to disk (with a SHA-256 checksum) as an audit record and
for manual recovery.
"""

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from lxml import etree

from netrewind.xmlutil import NATIVE_NS, NSMAP, parse, to_string

log = logging.getLogger(__name__)

#: Back up the Cisco native model only - this is what ``show running-config``
#: shows, and it keeps the file small and readable.
NATIVE_FILTER = '<native xmlns="{}"/>'.format(NATIVE_NS)


@dataclass
class Backup:
    host: str
    taken_at: datetime
    data: etree._Element
    path: Optional[Path] = None
    sha256: Optional[str] = None

    def find(self, xpath: str) -> Optional[etree._Element]:
        """Return the first element matching ``xpath`` (relative to ``<data>``)."""
        found = self.data.xpath(xpath, namespaces=NSMAP)
        return found[0] if found else None

    @property
    def hostname(self) -> Optional[str]:
        el = self.find("n:native/n:hostname")
        return el.text if el is not None else None

    def to_xml(self) -> str:
        return to_string(self.data)


def _safe(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("_") or "device"


def take_backup(client, backup_dir: Path, label: str = "") -> Backup:
    """Fetch the running-config and save it as ``<host>_<UTC time>[_label].xml``."""
    data = client.get_config(filter_xml=NATIVE_FILTER)
    taken_at = datetime.now(timezone.utc)
    backup = Backup(host=client.settings.host, taken_at=taken_at, data=data)

    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stem = "{}_{}".format(_safe(backup.host), taken_at.strftime("%Y%m%dT%H%M%SZ"))
    if label:
        stem += "_" + _safe(label)
    xml_text = backup.to_xml()
    path = backup_dir / (stem + ".xml")
    path.write_text(xml_text, encoding="utf-8")

    backup.path = path
    backup.sha256 = hashlib.sha256(xml_text.encode("utf-8")).hexdigest()
    meta = {
        "host": backup.host,
        "hostname": backup.hostname,
        "taken_at": taken_at.isoformat(),
        "file": path.name,
        "sha256": backup.sha256,
        "label": label,
    }
    path.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    log.info("Saved running-config backup to %s (sha256 %s)", path, backup.sha256[:12])
    return backup


def load_backup(path: Path) -> Backup:
    """Load a backup file written by :func:`take_backup` and check its checksum."""
    path = Path(path)
    xml_text = path.read_text(encoding="utf-8")
    meta_path = path.with_suffix(".json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    digest = hashlib.sha256(xml_text.encode("utf-8")).hexdigest()
    if meta.get("sha256") and meta["sha256"] != digest:
        raise ValueError("Backup {} has been modified (checksum mismatch)".format(path))
    taken_at = (datetime.fromisoformat(meta["taken_at"]) if "taken_at" in meta
                else datetime.fromtimestamp(path.stat().st_mtime, timezone.utc))
    return Backup(host=meta.get("host", "unknown"), taken_at=taken_at,
                  data=parse(xml_text), path=path, sha256=digest)
