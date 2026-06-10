import pytest

from network_mcp import operations

INVENTORY = """
devices:
  - name: rtr-01
    host: 192.0.2.11
    platform: cisco_ios
  - name: rtr-02
    host: 192.0.2.12
    platform: cisco_ios
"""

RULES = """
rules:
  - id: ntp-primary
    description: NTP 10.0.0.10 required
    platform: cisco_ios
    must_match: '^ntp server 10\\.0\\.0\\.10'
  - id: no-telnet
    description: telnet forbidden on VTY
    platform: cisco_ios
    must_not_match: 'transport input .*telnet'
"""

COMPLIANT_CONFIG = "hostname rtr-01\nntp server 10.0.0.10\nline vty 0 4\n transport input ssh\n"
NON_COMPLIANT_CONFIG = "hostname rtr-02\nline vty 0 4\n transport input telnet ssh\n"


@pytest.fixture
def env(tmp_path, monkeypatch):
    inventory = tmp_path / "devices.yml"
    inventory.write_text(INVENTORY)
    rules = tmp_path / "rules.yml"
    rules.write_text(RULES)
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    (backup_dir / "rtr-01_20260610-120000.cfg").write_text(COMPLIANT_CONFIG)
    (backup_dir / "rtr-02_20260610-120000.cfg").write_text(NON_COMPLIANT_CONFIG)

    monkeypatch.setenv("NETMCP_INVENTORY", str(inventory))
    monkeypatch.setenv("NETMCP_RULES", str(rules))
    monkeypatch.setenv("NETMCP_BACKUP_DIR", str(backup_dir))
    return tmp_path


def test_list_devices(env):
    devices = operations.list_devices()
    assert [d["name"] for d in devices] == ["rtr-01", "rtr-02"]
    assert devices[0]["platform"] == "cisco_ios"


def test_list_backups(env):
    backups = operations.list_backups()
    assert {b["device"] for b in backups} == {"rtr-01", "rtr-02"}


def test_get_latest_config(env):
    assert operations.get_latest_config("rtr-01") == COMPLIANT_CONFIG


def test_get_latest_config_unknown_device(env):
    with pytest.raises(ValueError, match="not in the inventory"):
        operations.get_latest_config("nope")


def test_get_latest_config_without_backup(env, tmp_path):
    (tmp_path / "backups" / "rtr-01_20260610-120000.cfg").unlink()
    with pytest.raises(ValueError, match="no saved backup"):
        operations.get_latest_config("rtr-01")


def test_run_audit(env):
    report = operations.run_audit()

    assert report["total_devices"] == 2
    assert report["total_violations"] == 2
    by_device = {entry["device"]: entry for entry in report["results"]}
    assert by_device["rtr-01"]["status"] == "compliant"
    assert by_device["rtr-02"]["status"] == "non-compliant"
    assert {f["rule_id"] for f in by_device["rtr-02"]["findings"]} == {"ntp-primary", "no-telnet"}


def test_create_backup_requires_credentials(env, monkeypatch):
    monkeypatch.delenv("NETOPS_USER", raising=False)
    monkeypatch.delenv("NETOPS_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="NETOPS_USER"):
        operations.create_backup("rtr-01")


def test_create_backup_uses_netops_tools(env, tmp_path, monkeypatch):
    def fake_backup(device, username, password, output_dir):
        assert (username, password) == ("admin", "secret")
        return tmp_path / "backups" / f"{device.name}_fake.cfg"

    monkeypatch.setenv("NETOPS_USER", "admin")
    monkeypatch.setenv("NETOPS_PASSWORD", "secret")
    monkeypatch.setattr(operations, "backup_device", fake_backup)

    result = operations.create_backup("rtr-01")
    assert result["device"] == "rtr-01"
    assert result["saved_to"].endswith("rtr-01_fake.cfg")
