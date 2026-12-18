# Lessons Learned

## What went well
- **Picking LXC containers instead of full VMs:** Running full KVM guests on a nested Proxmox cluster is slow and eats RAM fast. Going with Ubuntu 24.04 LXCs meant clones booted in seconds and the whole lab stayed well under the cluster's memory limits.
- **Building the golden template over the Proxmox API:** Since my `babaak` account didn't have root or `sudo` on `pve-1`, doing the template build from `vmg-mgmt-1` through `proxmoxer` and a scoped API token (`babaak@pam!cli`) kept everything self-contained on the control node without needing host shell access.
- **Logging failed requests in SQLite:** Writing `REJECTED` and `PENDING_APPROVAL` rows to the `changes` table before exiting gave me a real audit trail for guardrail tests without adding much code.

## What broke or took longer than expected
- **Scoped API token permissions:** With Privilege Separation turned on, giving `babaak@pam!cli` access to `/pool/vmg-pool` wasn't enough. Proxmox threw 403s until I also bound `VMGProvisioner` to `/sdn/zones/localnetwork/vmbr0` (`SDN.Use`) and `/storage/local` (`Datastore.AllocateSpace|Datastore.Audit`).
- **Proxmox API quirks:** VMID `9000` was already taken by an older lab VM on `pve-1`, so I had to move the golden template to `9001`. After that, `vzcreate` exited with `WARNINGS: 1` instead of `OK` (which tripped my task waiter), and resizing a `web-sm` clone threw a `500: disk is already at specified size` error because template `9001` was already 8 GB.
- **Bootstrap order on `vmg-mgmt-1`:** I built template `9001` before generating `/root/.ssh/id_ed25519` on `vmg-mgmt-1`. Cloning worked fine, but Ansible immediately failed SSH auth until I generated the keypair and rebuilt the template so the public key got baked in.

## What I'd do differently next time
- **Write a quick pre-flight script first:** Having one script check for `.venv`, `ansible`, `sqlite3`, `/root/.ssh/id_ed25519.pub`, and API token access across `/pool`, `/storage`, and `/sdn` would have caught almost every snag before I even tried to clone a container.
- **Auto-update Prometheus targets:** Right now `vmg-mon-1` scrapes `node_exporter`, but wiring `provision.py` and `decommission.py` to update `targets.json` automatically would remove the last manual step.

## Advice for next year's students
Go with LXC containers if you're on nested Proxmox, and test your scoped API token against `/pool`, `/storage`, and `/sdn` paths early. Figuring out the exact Proxmox permission paths up front saves a ton of back-and-forth once you start writing the provisioning scripts.
