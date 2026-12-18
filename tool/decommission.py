#!/usr/bin/env python3
import argparse
import datetime
import os
import sqlite3
import sys
import time
import urllib3
from proxmoxer import ProxmoxAPI

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_DIR = "/opt/vmg-provisioning"
DB_PATH = f"{BASE_DIR}/state/cmdb.db"

def load_env(path=f"{BASE_DIR}/.env"):
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k, v)

def wait_for_task(proxmox, node, upid, timeout=180):
    start = time.time()
    while time.time() - start < timeout:
        st = proxmox.nodes(node).tasks(upid).status.get()
        if st.get("status") == "stopped":
            return
        time.sleep(2)

def main():
    load_env()
    parser = argparse.ArgumentParser(description="VMG Decommission CLI")
    parser.add_argument("--hostname", required=True, help="Hostname to decommission")
    parser.add_argument("--requester", required=True, help="Who requested decommissioning")
    args = parser.parse_args()

    conn = sqlite3.connect(DB_PATH)
    row = conn.execute(
        "SELECT vmid, offering, ip_address FROM inventory WHERE hostname=? AND status='ACTIVE'",
        (args.hostname,),
    ).fetchone()

    if not row:
        print(f"[-] No ACTIVE machine found with hostname '{args.hostname}'")
        sys.exit(1)

    vmid, offering, ip = row
    user, token_name = os.environ["PROXMOX_TOKEN_ID"].split("!")
    node = os.environ["PROXMOX_NODE"]

    proxmox = ProxmoxAPI(
        os.environ["PROXMOX_HOST"],
        user=user,
        token_name=token_name,
        token_value=os.environ["PROXMOX_TOKEN_SECRET"],
        verify_ssl=False,
    )

    print(f"[*] Stopping VMID {vmid} ({args.hostname})...")
    try:
        wait_for_task(proxmox, node, proxmox.nodes(node).lxc(vmid).status.stop.post())
    except Exception:
        pass

    print(f"[*] Deleting VMID {vmid}...")
    wait_for_task(proxmox, node, proxmox.nodes(node).lxc(vmid).delete(purge=1))

    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    conn.execute("UPDATE inventory SET status='DECOMMISSIONED' WHERE vmid=?", (vmid,))
    conn.execute(
        "INSERT INTO changes (requester, action, offering, hostname, approver, status, reason, timestamp) VALUES (?, 'DECOMMISSION', ?, ?, NULL, 'COMPLETED', ?, ?)",
        (args.requester, offering, args.hostname, f"Removed VMID {vmid} ({ip})", ts),
    )
    conn.commit()
    conn.close()
    print(f"[+] Decommissioned {args.hostname} (VMID {vmid}) and updated inventory/changes.")

if __name__ == "__main__":
    main()
