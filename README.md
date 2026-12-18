# Valley Medical Group - Self-Service Provisioning & Golden Images

CYBER 444 final project (Option I5).

I decided on this project to better learn how to automate making VMs and because Valley Medical was taking so long to automate setup its VMs when requests came in. I decided to use Ubuntu 24.04 LXC containers to keep everything pretty fast. Also, everything I did clones off a single template (`VMID 9001`, aka the golden one), then gets configured by Ansible, and sends logs to a SQLite database on the management box.

## File Locations:
The write-ups are under `docs/`:
- [Service Catalog & Workflow](docs/service-catalog.md)
- [Standards](docs/standards.md)
- [Architecture Diagram](docs/architecture.png)
- [Lessons Learned](docs/lessons-learned.md)

The rest is the actual automation. `catalog/offerings.yaml` has the three container sizes. `image-builder/` talks to the Proxmox API to build template `9001`. `ansible/` applies the baseline (`vmgadmin`, SSH lockdown, `systemd-timesyncd`, `rsyslog`, and `prometheus-node-exporter`). `tool/` has `init_db.py`, `provision.py`, and `decommission.py`.

## Lab layout
All of this sits on `pve-1` through `pve-3` (`172.19.4.2-4`), using `labstorage` and `vmbr0` (`172.19.4.0/24`).

| Hostname | VMID | Role | IP | Sizing |
| --- | --- | --- | --- | --- |
| `vmg-mgmt-1` | 300 | Control node (CLI, Ansible, SQLite) | `172.19.4.200` | 1 GB / 10 GB |
| `vmg-log-1` | 301 | rsyslog server (TCP/UDP 514) | `172.19.4.201` | 512 MB / 8 GB |
| `vmg-mon-1` | 302 | Prometheus (port 9090) | `172.19.4.202` | 1 GB / 10 GB |
| `vmg-ubuntu24-golden` | 9001 | Golden LXC template | - | 512 MB / 8 GB |
| Catalog builds | 400-439 | Provisioned containers | `172.19.4.210-249` | 0.5-2 GB / 8-20 GB |

## Prereqs
- Download the Ubuntu 24.04 LXC template to `local` storage on `pve-1` first.
- Make a scoped API token (`babaak@pam!cli`) with Privilege Separation checked. Bind the `VMGProvisioner` role to `/pool/vmg-pool`, `/storage/local`, `/storage/labstorage`, and `/sdn/zones/localnetwork/vmbr0`. Miss one of those and Proxmox will just kick back a 403.
- On `vmg-mgmt-1`, you'll need `python3`, `python3-venv`, `ansible`, `sqlite3`, `git`, `openssh-client`, and `curl`.

## Setup
Clone the repo to `/opt/vmg-provisioning` on `vmg-mgmt-1`:
```bash
git clone <YOUR_REPO_URL> /opt/vmg-provisioning
cd /opt/vmg-provisioning
```

Set up the venv and grab the Python packages:
```bash
python3 -m venv .venv
.venv/bin/pip install proxmoxer requests pyyaml
```

Make an Ed25519 key on `vmg-mgmt-1` before running the image builder. The script injects the public key into template `9001` so Ansible doesn't get locked out on first boot:
```bash
ssh-keygen -t ed25519 -f /root/.ssh/id_ed25519 -N "" -C "vmg-mgmt-1"
```

Create `/opt/vmg-provisioning/.env` with your token secret (it's in `.gitignore` so it won't get pushed):
```bash
cat << 'EOF' > .env
PROXMOX_HOST=172.19.4.2
PROXMOX_NODE=pve-1
PROXMOX_TOKEN_ID=babaak@pam!cli
PROXMOX_TOKEN_SECRET=<YOUR_SECRET>
PROXMOX_POOL=vmg-pool
PROXMOX_STORAGE=labstorage
BASE_TEMPLATE=local:vztmpl/ubuntu-24.04-standard_24.04-2_amd64.tar.zst
GOLDEN_VMID=9001
GOLDEN_TMP_IP=172.19.4.249
LAB_GW=172.19.4.1
EOF
chmod 600 .env
```

Build the template and initialize the database:
```bash
./image-builder/build-image.sh
.venv/bin/python tool/init_db.py
```

## Usage
Auto-approved web container:
```bash
.venv/bin/python tool/provision.py --offering web-sm --requester bbaak --hostname vmg-web-bbaak-01
```

Database container (needs someone else to approve it):
```bash
.venv/bin/python tool/provision.py --offering db-md --requester bbaak --hostname vmg-db-bbaak-01 --approved-by manager1
```

Decommission a container:
```bash
.venv/bin/python tool/decommission.py --hostname vmg-web-bbaak-01 --requester bbaak
```

Check what's in SQLite:
```bash
sqlite3 -header -column state/cmdb.db "SELECT * FROM inventory;"
sqlite3 -header -column state/cmdb.db "SELECT * FROM changes;"
```
