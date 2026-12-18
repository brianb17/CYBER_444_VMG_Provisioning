#!/usr/bin/env python3
import argparse
import datetime
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib3
import yaml
from proxmoxer import ProxmoxAPI

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_DIR = "/opt/vmg-provisioning"
CATALOG_PATH = f"{BASE_DIR}/catalog/offerings.yaml"
DB_PATH = f"{BASE_DIR}/state/cmdb.db"
ANSIBLE_PLAYBOOK = f"{BASE_DIR}/ansible/site.yml"
NAME_REGEX = re.compile(r"^vmg-(web|db|dev)-[a-z0-9]{2,12}-\d{2}$")
QUOTA_LIMIT = 3
IP_POOL_START = 210
IP_POOL_END = 249

def load_env(path=f"{BASE_DIR}/.env"):
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k, v)

def log_change(conn, requester, action, offering, hostname, approver, status, reason):
    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO changes (requester, action, offering, hostname, approver, status, reason, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (requester, action, offering, hostname, approver, status, reason, ts),
    )
    conn.commit()

def wait_for_task(proxmox, node, upid, timeout=180):
    start = time.time()
    while time.time() - start < timeout:
        st = proxmox.nodes(node).tasks(upid).status.get()
        if st.get("status") == "stopped":
            exit_status = st.get("exitstatus", "")
            if exit_status != "OK" and not exit_status.startswith("WARNINGS:"):
                raise RuntimeError(f"Task {upid} failed: {exit_status}")
            return
        time.sleep(2)
    raise TimeoutError(f"Task {upid} timed out")

def pick_next_ip(conn):
    used = {
        r[0] for r in conn.execute("SELECT ip_address FROM inventory WHERE status='ACTIVE'").fetchall()
    }
    for last in range(IP_POOL_START, IP_POOL_END + 1):
        candidate = f"172.19.4.{last}"
        if candidate not in used:
            return candidate
    raise RuntimeError("No free IPs left in 172.19.4.210-249")

def main():
    load_env()
    parser = argparse.ArgumentParser(description="VMG Self-Service Provisioning CLI")
    parser.add_argument("--offering", required=True, help="Catalog offering ID (web-sm, db-md, dev-sm)")
    parser.add_argument("--requester", required=True, help="Username of requester")
    parser.add_argument("--hostname", required=True, help="Hostname (vmg-<web|db|dev>-<owner>-<01..99>)")
    parser.add_argument("--approved-by", default=None, help="Approver username (must differ from requester)")
    args = parser.parse_args()

    with open(CATALOG_PATH) as f:
        offerings = yaml.safe_load(f)["offerings"]

    conn = sqlite3.connect(DB_PATH)

    if args.offering not in offerings:
        log_change(conn, args.requester, "PROVISION", args.offering, args.hostname, args.approved_by, "REJECTED", "Unknown offering")
        print(f"[-] REJECTED: Unknown offering '{args.offering}'. Valid options: {', '.join(offerings.keys())}")
        sys.exit(1)

    spec = offerings[args.offering]

    # Guardrail 1: Naming standard
    if not NAME_REGEX.match(args.hostname):
        reason = "Hostname does not match ^vmg-(web|db|dev)-[a-z0-9]{2,12}-\\d{2}$"
        log_change(conn, args.requester, "PROVISION", args.offering, args.hostname, args.approved_by, "REJECTED", reason)
        print(f"[-] REJECTED (Naming Standard): {reason}")
        sys.exit(1)

    # Guardrail 2: Per-requester quota (3 active machines)
    active_count = conn.execute(
        "SELECT COUNT(*) FROM inventory WHERE owner=? AND status='ACTIVE'", (args.requester,)
    ).fetchone()[0]
    if active_count >= QUOTA_LIMIT:
        reason = f"Quota exceeded ({active_count}/{QUOTA_LIMIT} active machines)"
        log_change(conn, args.requester, "PROVISION", args.offering, args.hostname, args.approved_by, "REJECTED", reason)
        print(f"[-] REJECTED (Quota): {reason}")
        sys.exit(1)

    # Guardrail 3: Approval required for larger sizes (db-md)
    if spec.get("approval_required", False):
        if not args.approved_by or args.approved_by == args.requester:
            reason = "Approval required from someone other than the requester"
            log_change(conn, args.requester, "PROVISION", args.offering, args.hostname, args.approved_by, "PENDING_APPROVAL", reason)
            print(f"[-] HELD (Approval Required): {reason}")
            sys.exit(1)

    # Connect to Proxmox with scoped API token
    user, token_name = os.environ["PROXMOX_TOKEN_ID"].split("!")
    node = os.environ["PROXMOX_NODE"]
    golden_vmid = int(os.environ.get("GOLDEN_VMID", "9001"))
    gw = os.environ.get("LAB_GW", "172.19.4.1")

    proxmox = ProxmoxAPI(
        os.environ["PROXMOX_HOST"],
        user=user,
        token_name=token_name,
        token_value=os.environ["PROXMOX_TOKEN_SECRET"],
        verify_ssl=False,
    )

    ip = pick_next_ip(conn)
    new_vmid = 400 + int(ip.split(".")[-1]) - IP_POOL_START

    print(f"[*] Cloning template {golden_vmid} -> VMID {new_vmid} ({args.hostname}, {ip})...")
    wait_for_task(
        proxmox, node,
        proxmox.nodes(node).lxc(golden_vmid).clone.post(
            newid=new_vmid,
            hostname=args.hostname,
            pool=os.environ["PROXMOX_POOL"],
            full=1,
        )
    )

    print(f"[*] Applying catalog sizing ({spec['cores']} vCPU, {spec['memory']} MB RAM, {spec['disk_gb']} GB disk)...")
    proxmox.nodes(node).lxc(new_vmid).config.put(
        cores=spec["cores"],
        memory=spec["memory"],
        swap=spec["swap"],
        net0=f"name=eth0,bridge=vmbr0,ip={ip}/24,gw={gw}",
    )
    try:
        proxmox.nodes(node).lxc(new_vmid).resize.put(disk="rootfs", size=f"{spec['disk_gb']}G")
    except Exception as e:
        if "already at specified size" not in str(e):
            raise

    print(f"[*] Starting container {new_vmid}...")
    wait_for_task(proxmox, node, proxmox.nodes(node).lxc(new_vmid).status.start.post())
    time.sleep(8)

    print(f"[*] Running Ansible baseline against {ip}...")
    env = os.environ.copy()
    env["ANSIBLE_CONFIG"] = f"{BASE_DIR}/ansible/ansible.cfg"
    res = subprocess.run(
        ["ansible-playbook", "-i", f"{ip},", "-u", "root", "--private-key", "/root/.ssh/id_ed25519", ANSIBLE_PLAYBOOK],
        env=env,
    )
    if res.returncode != 0:
        log_change(conn, args.requester, "PROVISION", args.offering, args.hostname, args.approved_by, "FAILED", "Ansible baseline failed")
        print("[-] Ansible baseline failed.")
        sys.exit(1)

    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO inventory (vmid, hostname, offering, owner, ip_address, status, created_at) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?)",
        (new_vmid, args.hostname, args.offering, args.requester, ip, now),
    )
    log_change(conn, args.requester, "PROVISION", args.offering, args.hostname, args.approved_by, "COMPLETED", f"Provisioned VMID {new_vmid} at {ip}")
    conn.close()

    print(f"[+] SUCCESS: {args.hostname} (VMID {new_vmid}) is live at {ip} and baselined!")

if __name__ == "__main__":
    main()
