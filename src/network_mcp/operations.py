"""Domain operations behind the MCP tools.

Thin bridge to netops-tools, kept separate from the MCP layer so the
logic stays directly unit-testable. Configuration is read from the
environment per call, so a running server picks up changes without a
restart.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from netops_tools.audit import audit_config, load_rules
from netops_tools.backup import backup_device
from netops_tools.inventory import Device, load_inventory


@dataclass(frozen=True)
class Settings:
    inventory_path: Path
    rules_path: Path
    backup_dir: Path


def get_settings() -> Settings:
    return Settings(
        inventory_path=Path(os.environ.get("NETMCP_INVENTORY", "examples/devices.yml")),
        rules_path=Path(os.environ.get("NETMCP_RULES", "examples/rules.yml")),
        backup_dir=Path(os.environ.get("NETMCP_BACKUP_DIR", "backups")),
    )


def _find_device(name: str) -> Device:
    settings = get_settings()
    device = next((d for d in load_inventory(settings.inventory_path) if d.name == name), None)
    if device is None:
        raise ValueError(f"device {name!r} is not in the inventory")
    return device


def _latest_backup(backup_dir: Path, device_name: str) -> Path | None:
    backups = sorted(backup_dir.glob(f"{device_name}_*.cfg"))
    return backups[-1] if backups else None


def list_devices() -> list[dict]:
    settings = get_settings()
    return [asdict(device) for device in load_inventory(settings.inventory_path)]


def list_backups() -> list[dict]:
    settings = get_settings()
    if not settings.backup_dir.is_dir():
        return []
    return [
        {
            "filename": path.name,
            "device": path.stem.rsplit("_", 2)[0],
            "size_bytes": path.stat().st_size,
            "modified_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(),
        }
        for path in sorted(settings.backup_dir.glob("*.cfg"))
    ]


def get_latest_config(device_name: str) -> str:
    settings = get_settings()
    _find_device(device_name)
    backup = _latest_backup(settings.backup_dir, device_name)
    if backup is None:
        raise ValueError(
            f"no saved backup for {device_name!r} — run the backup_device tool first"
        )
    return backup.read_text()


def run_audit() -> dict:
    settings = get_settings()
    rules = load_rules(settings.rules_path)
    results = []
    total_violations = 0

    for device in load_inventory(settings.inventory_path):
        backup = _latest_backup(settings.backup_dir, device.name)
        if backup is None:
            results.append({"device": device.name, "status": "skipped", "findings": []})
            continue
        findings = audit_config(device.name, device.platform, backup.read_text(), rules)
        total_violations += len(findings)
        results.append(
            {
                "device": device.name,
                "status": "non-compliant" if findings else "compliant",
                "findings": [
                    {"rule_id": f.rule_id, "description": f.description} for f in findings
                ],
            }
        )

    return {
        "total_devices": len(results),
        "total_violations": total_violations,
        "results": results,
    }


def create_backup(device_name: str) -> dict:
    settings = get_settings()
    device = _find_device(device_name)
    try:
        username = os.environ["NETOPS_USER"]
        password = os.environ["NETOPS_PASSWORD"]
    except KeyError as missing:
        raise RuntimeError(f"environment variable {missing} is not set") from None

    destination = backup_device(device, username, password, settings.backup_dir)
    return {"device": device.name, "saved_to": str(destination)}
