# Service Catalog & Request Workflow

All of the offerings live in `catalog/offerings.yaml` instead of being hardcoded into the Python scripts. If a size needs to change later, you just edit the YAML. Every build clones from the same unprivileged Ubuntu 24.04 LXC golden template (`VMID 9001`, `vmg-ubuntu24-golden`).

## Offerings
| Offering ID | Name | vCPU | RAM | Swap | Disk | What it's for | Approval needed? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `web-sm` | Small Web Server | 1 | 512 MB | 256 MB | 8 GB | Internal static sites or reverse proxies | No (auto-approved) |
| `db-md` | Database Server | 2 | 2048 MB | 512 MB | 20 GB | Internal SQL and reporting backends | Yes (approver != requester) |
| `dev-sm` | Developer Workstation | 1 | 1024 MB | 256 MB | 12 GB | Isolated build and test boxes | No (auto-approved) |

Each active container counts as 1 slot against a requester's 3-machine quota.

## How a request runs
1. Someone runs `tool/provision.py` with `--offering`, `--requester`, and `--hostname` (plus `--approved-by` if they're asking for a `db-md` box).
2. The script reads `catalog/offerings.yaml` and checks that the offering ID actually exists.
3. Before touching Proxmox, it runs three guardrail checks:
   - Hostname has to match `^vmg-(web|db|dev)-[a-z0-9]{2,12}-\d{2}$`.
   - The requester has to have fewer than 3 `ACTIVE` containers in `state/cmdb.db`.
   - If the offering has `approval_required: true` (`db-md`), `--approved-by` has to be passed in and can't be the same username as `--requester`.
4. If any check fails, the script writes a `REJECTED` or `PENDING_APPROVAL` row to the `changes` table in SQLite and exits right there. Nothing gets created on Proxmox.
5. If everything passes, `provision.py` grabs the next free IP in `172.19.4.210-249` (which maps directly to VMIDs `400-439`), clones template `9001` using the scoped `babaak@pam!cli` token, applies the CPU/RAM/swap/IP settings, and resizes the root disk if the offering asks for more than the template's 8 GB.
6. Once the container boots, the script runs `ansible/site.yml` against the new IP to apply the baseline role, then writes an `ACTIVE` row to `inventory` and a `COMPLETED` row to `changes`.

## Turnaround time
Doing these builds by hand took around two weeks with tickets and manual setup. With the CLI and template `9001`, a request goes from command to a baselined, SSH-ready container in roughly 30 to 90 seconds.
