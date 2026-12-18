#!/usr/bin/env python3
import os
import sys
import time
import urllib3
from proxmoxer import ProxmoxAPI

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

HOST = os.environ["PROXMOX_HOST"]
NODE = os.environ["PROXMOX_NODE"]
TOKEN_ID = os.environ["PROXMOX_TOKEN_ID"]  # e.g. babaak@pam!cli
TOKEN_SECRET = os.environ["PROXMOX_TOKEN_SECRET"]
POOL = os.environ["PROXMOX_POOL"]
STORAGE = os.environ["PROXMOX_STORAGE"]
BASE_TEMPLATE = os.environ["BASE_TEMPLATE"]
VMID = int(os.environ.get("GOLDEN_VMID", "9000"))
TMP_IP = os.environ.get("GOLDEN_TMP_IP", "172.19.4.249")
GW = os.environ.get("LAB_GW", "172.19.4.1")

user, token_name = TOKEN_ID.split("!")
proxmox = ProxmoxAPI(
    HOST,
    user=user,
    token_name=token_name,
    token_value=TOKEN_SECRET,
    verify_ssl=False,
)

def wait_for_task(upid: str, timeout: int = 180):
    start = time.time()
    while time.time() - start < timeout:
        status = proxmox.nodes(NODE).tasks(upid).status.get()
        if status.get("status") == "stopped":
            exit_status = status.get("exitstatus", "")
            if exit_status != "OK" and not exit_status.startswith("WARNINGS:"):
                raise RuntimeError(f"Task {upid} failed: {status.get('exitstatus')}")
            return
        time.sleep(2)
    raise TimeoutError(f"Task {upid} timed out")

def remove_existing_if_present():
    existing = [ct["vmid"] for ct in proxmox.nodes(NODE).lxc.get()]
    if VMID in existing:
        print(f"[*] Removing existing VMID {VMID}...")
        cur = proxmox.nodes(NODE).lxc(VMID).status.current.get()
        if cur.get("status") == "running":
            wait_for_task(proxmox.nodes(NODE).lxc(VMID).status.stop.post())
        wait_for_task(proxmox.nodes(NODE).lxc(VMID).delete(purge=1))

def main():
    remove_existing_if_present()

    print(f"[*] Creating temporary container {VMID} from {BASE_TEMPLATE}...")
    ssh_pub_path = "/root/.ssh/id_ed25519.pub"
    ssh_keys = open(ssh_pub_path).read().strip() if os.path.exists(ssh_pub_path) else ""

    kwargs = {
        "vmid": VMID,
        "ostemplate": BASE_TEMPLATE,
        "hostname": "vmg-ubuntu24-golden",
        "pool": POOL,
        "storage": STORAGE,
        "rootfs": f"{STORAGE}:8",
        "cores": 1,
        "memory": 512,
        "swap": 256,
        "net0": f"name=eth0,bridge=vmbr0,ip={TMP_IP}/24,gw={GW}",
        "unprivileged": 1,
        "onboot": 0,
        "start": 0,
    }
    if ssh_keys:
        kwargs["ssh-public-keys"] = ssh_keys

    wait_for_task(proxmox.nodes(NODE).lxc.create(**kwargs))

    print(f"[*] Converting VMID {VMID} into a reusable template...")
    proxmox.nodes(NODE).lxc(VMID).template.post()
    print(f"[+] Golden template {VMID} created in pool '{POOL}' on '{STORAGE}'.")

if __name__ == "__main__":
    main()
