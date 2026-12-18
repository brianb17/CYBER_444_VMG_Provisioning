#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SCRIPT_DIR}/../.env"
VENV_PY="${SCRIPT_DIR}/../.venv/bin/python"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  source "$ENV_FILE"
  set +a
else
  echo "ERROR: Missing $ENV_FILE" >&2
  exit 1
fi

echo "[*] Building golden LXC template (VMID ${GOLDEN_VMID}) on ${PROXMOX_NODE}..."
"$VENV_PY" "${SCRIPT_DIR}/build_image.py"
echo "[+] Done! Golden template VMID ${GOLDEN_VMID} is ready for cloning."
