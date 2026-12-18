# Provisioning & Baseline Standards

Every rule in this doc is enforced in code—either by `image-builder/build-image.sh`, the Ansible `baseline` role, `tool/provision.py`, or `tool/decommission.py`. Nothing here is left to manual checklists.

## Naming standard
Hostnames follow `vmg-<role>-<owner>-<seq>`, checked against `^vmg-(web|db|dev)-[a-z0-9]{2,12}-\d{2}$` before `provision.py` ever talks to Proxmox. Valid examples are `vmg-web-bbaak-01`, `vmg-db-jdoe-02`, or `vmg-dev-asmith-01`. Anything that doesn't match gets blocked immediately and written to the `changes` table as `REJECTED`.

## Baseline configuration
Right after a container boots, `provision.py` runs `ansible/site.yml` to apply the `baseline` role. Every provisioned box gets the exact same setup:
- **Admin account:** Creates `vmgadmin` with passwordless `sudo` via `/etc/sudoers.d/90-vmgadmin` (`0440`, checked with `visudo`).
- **SSH lockdown:** Copies `vmg-mgmt-1`'s Ed25519 public key into `vmgadmin`'s `authorized_keys`, then sets `PermitRootLogin no` and `PasswordAuthentication no` in `/etc/ssh/sshd_config`.
- **Time sync:** Installs, enables, and starts `systemd-timesyncd`.
- **Central logging:** Installs `rsyslog`, drops `/etc/rsyslog.d/99-forward.conf` (`*.* @@172.19.4.201:514`) to forward logs over TCP to `vmg-log-1`, and restarts the service.
- **Monitoring:** Installs and starts `prometheus-node-exporter` on port `9100` so `vmg-mon-1` can scrape it.

## Quotas, approvals, and isolation
- **3-machine limit:** A requester can have at most 3 `ACTIVE` containers at once. `provision.py` checks `SELECT COUNT(*) FROM inventory WHERE owner=? AND status='ACTIVE'` before cloning.
- **Separation of duties:** Any offering with `approval_required: true` (`db-md`) requires `--approved-by <user>`, and that username cannot match `--requester`. Missing or self-approved requests are logged as `PENDING_APPROVAL` and stopped.
- **Network & pool boundaries:** Self-service containers only pull IPs from `172.19.4.210-249` (mapped to VMIDs `400-439`) and stay inside the `vmg-pool` resource pool so they don't collide with other lab VMs.

## Golden image lifecycle
Template `9001` (`vmg-ubuntu24-golden`) is built from `local:vztmpl/ubuntu-24.04-standard_24.04-2_amd64.tar.zst` by running `./image-builder/build-image.sh` with the scoped `babaak@pam!cli` API token—never `root@pam`.

The template should be rebuilt:
- Once a month to pick up fresh Ubuntu 24.04 template updates.
- Right away if a critical CVE hits base packages.
- Anytime `/root/.ssh/id_ed25519` on `vmg-mgmt-1` is rotated.

## Decommissioning
When a container isn't needed anymore, remove it with:
```bash
.venv/bin/python tool/decommission.py --hostname <name> --requester <user>
```

The script stops and purges the LXC through the Proxmox API, flips its `inventory.status` to `DECOMMISSIONED` (keeping the row for history while freeing the IP and quota slot), and adds a `DECOMMISSION` / `COMPLETED` entry to `changes`.
