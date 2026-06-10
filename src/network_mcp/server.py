"""MCP server exposing network operations as tools.

Runs over stdio by default, which is what Claude Code, Claude Desktop
and other MCP clients expect:

    network-mcp
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import operations

mcp = FastMCP(
    "network-operations",
    instructions=(
        "Tools for operating a Cisco/Juniper network: device inventory, "
        "configuration backups and compliance audits. All tools are "
        "read-only except backup_device, which connects to the device "
        "over SSH to pull its running configuration."
    ),
)


@mcp.tool()
def list_devices() -> list[dict]:
    """List every network device in the inventory.

    Call this first to discover device names, management IPs and
    platforms (cisco_ios, juniper_junos, ...). Read-only.
    """
    return operations.list_devices()


@mcp.tool()
def list_backups() -> list[dict]:
    """List the saved configuration backups (device, size, timestamp).

    Call this to check whether a device has a recent backup before
    reading its config or running an audit. Read-only.
    """
    return operations.list_backups()


@mcp.tool()
def get_device_config(device_name: str) -> str:
    """Return the most recent saved running configuration of a device.

    Call this when the user asks what is configured on a device (VLANs,
    interfaces, routing, NTP, ACLs...). Reads the latest backup file —
    it does NOT connect to the device. If there is no backup yet, run
    backup_device first.
    """
    return operations.get_latest_config(device_name)


@mcp.tool()
def run_compliance_audit() -> dict:
    """Audit the latest backup of every device against the compliance rules.

    Call this when the user asks about compliance, security posture or
    configuration drift. Offline and read-only: it checks saved backups,
    so it is always safe to run. Returns per-device status and the rule
    violations found.
    """
    return operations.run_audit()


@mcp.tool()
def backup_device(device_name: str) -> dict:
    """Connect to a device over SSH and save its running configuration.

    The only tool that touches the network. Call it when the user asks
    for a fresh backup, or before get_device_config / the audit when no
    recent backup exists. Requires NETOPS_USER and NETOPS_PASSWORD in
    the server's environment.
    """
    return operations.create_backup(device_name)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
