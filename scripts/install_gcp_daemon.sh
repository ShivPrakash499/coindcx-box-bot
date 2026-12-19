#!/usr/bin/env bash
# ==============================================================================
# One-Click 24/7 Headless v37 AutoTrade Daemon Installer for GCP Free-Tier VM
# Target VM: coindcx-static-proxy (Debian 12 e2-micro, Static IP 35.230.95.39)
#
# Runs alongside tinyproxy on the exact allowlisted static IP with direct egress,
# 1 GB swapfile (OOM protection), systemd auto-restart on boot/crash, and automatic
# Streamlit Cloud standby/failover via Google Sheet heartbeat.
#
# Usage (inside GCP VM SSH terminal):
#   curl -sSL https://raw.githubusercontent.com/ShivPrakash499/coindcx-box-bot/main/scripts/install_gcp_daemon.sh | sudo bash
#
# Optional: after installing, import secrets directly from Streamlit Cloud TOML:
#   sudo bash /opt/coindcx-box-bot/scripts/install_gcp_daemon.sh --import-toml /tmp/secrets.toml
# ==============================================================================
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/ShivPrakash499/coindcx-box-bot.git}"
BRANCH="${BRANCH:-main}"
INSTALL_DIR="/opt/coindcx-box-bot"
SERVICE_NAME="coindcx-daemon"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

import_streamlit_toml() {
  local toml_path="$1"
  if [[ ! -f "$toml_path" ]]; then
    echo "ERROR: TOML file not found: $toml_path" >&2
    exit 1
  fi
  python3 - "$toml_path" "$INSTALL_DIR" <<'PY'
import json
import os
import sys
import tomllib

toml_path, install_dir = sys.argv[1], sys.argv[2]
with open(toml_path, "rb") as f:
    data = tomllib.load(f)

env_lines = [
    "APP_DEPLOYMENT_ID=main",
    "COINDCX_DIRECT_EGRESS=1",
    "COINDCX_STATIC_IP=35.230.95.39",
    "GOOGLE_SHEET_NAME=Crypto_Trades_Journal",
    "APP_WEB_URL=https://shiv-prakash-trade-assistant.streamlit.app",
]

wanted_keys = (
    "COINDCX_API_KEY",
    "COINDCX_API_SECRET",
    "GMAIL_SENDER",
    "GMAIL_APP_PASSWORD",
    "GMAIL_RECEIVER",
    "SENDER_EMAIL",
    "SENDER_APP_PASSWORD",
    "RECEIVER_EMAIL",
    "GOOGLE_SHEET_NAME",
)

found = {}
for k in wanted_keys:
    if k in data and isinstance(data[k], (str, int, float)):
        found[k] = str(data[k]).strip()
    else:
        for v in data.values():
            if isinstance(v, dict) and k in v and isinstance(v[k], (str, int, float)):
                found[k] = str(v[k]).strip()
                break

for k, v in found.items():
    if k == "GOOGLE_SHEET_NAME":
        env_lines = [ln for ln in env_lines if not ln.startswith("GOOGLE_SHEET_NAME=")]
    safe_v = v.replace('"', '\\"')
    env_lines.append(f'{k}="{safe_v}"')

env_path = os.path.join(install_dir, ".env")
with open(env_path, "w", encoding="utf-8") as f:
    f.write("\n".join(env_lines) + "\n")
os.chmod(env_path, 0o600)

sa = data.get("gcp_service_account")
if not isinstance(sa, dict) and isinstance(data.get("GOOGLE_CREDENTIALS_JSON"), str):
    sa = json.loads(data["GOOGLE_CREDENTIALS_JSON"])
if isinstance(sa, dict) and sa.get("private_key"):
    creds_path = os.path.join(install_dir, "credentials.json")
    with open(creds_path, "w", encoding="utf-8") as f:
        json.dump(sa, f, indent=2)
    os.chmod(creds_path, 0o600)
    print(f"Wrote {creds_path} (chmod 600)")
else:
    print("WARNING: [gcp_service_account] not found in TOML; Google Sheet sync requires credentials.json")

print(f"Wrote {env_path} with keys: {sorted(found.keys())} (chmod 600)")
PY
  rm -f "$toml_path"
  echo "Removed temporary TOML file ($toml_path)."
  systemctl restart "${SERVICE_NAME}"
  sleep 3
  systemctl status "${SERVICE_NAME}" --no-pager -l | head -n 25
  exit 0
}

if [[ "${1:-}" == "--import-toml" ]]; then
  import_streamlit_toml "${2:-}"
fi

echo "[1/6] Ensuring 1 GB swapfile on e2-micro (prevents OOM during pandas/numpy scans)..."
if ! swapon --show | grep -q "/swapfile"; then
  if [[ ! -f /swapfile ]]; then
    fallocate -l 1G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=1024
    chmod 600 /swapfile
    mkswap /swapfile
  fi
  swapon /swapfile
  grep -q "^/swapfile " /etc/fstab || echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

echo "[2/6] Installing system prerequisites (git, python3-venv) without touching tinyproxy..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -y -qq
apt-get install -y -qq git python3 python3-venv python3-pip ca-certificates

echo "[3/6] Cloning / updating ${REPO_URL} (${BRANCH}) into ${INSTALL_DIR}..."
if [[ -d "${INSTALL_DIR}/.git" ]]; then
  git -C "${INSTALL_DIR}" fetch origin "${BRANCH}"
  git -C "${INSTALL_DIR}" checkout "${BRANCH}"
  git -C "${INSTALL_DIR}" reset --hard "origin/${BRANCH}"
else
  git clone --branch "${BRANCH}" --single-branch "${REPO_URL}" "${INSTALL_DIR}"
fi

echo "[4/6] Creating lean Python virtualenv from requirements-daemon.txt..."
if [[ ! -d "${INSTALL_DIR}/.venv" ]]; then
  python3 -m venv "${INSTALL_DIR}/.venv"
fi
"${INSTALL_DIR}/.venv/bin/pip" install --quiet --upgrade pip
"${INSTALL_DIR}/.venv/bin/pip" install --quiet -r "${INSTALL_DIR}/requirements-daemon.txt"

echo "[5/6] Preparing secure .env template (if missing)..."
if [[ ! -f "${INSTALL_DIR}/.env" ]]; then
  cat > "${INSTALL_DIR}/.env" <<'ENVEOF'
# Populate manually OR run:
#   sudo bash /opt/coindcx-box-bot/scripts/install_gcp_daemon.sh --import-toml /tmp/secrets.toml
APP_DEPLOYMENT_ID=main
COINDCX_DIRECT_EGRESS=1
COINDCX_STATIC_IP=35.230.95.39
GOOGLE_SHEET_NAME=Crypto_Trades_Journal
APP_WEB_URL=https://shiv-prakash-trade-assistant.streamlit.app
COINDCX_API_KEY=
COINDCX_API_SECRET=
GMAIL_SENDER=
GMAIL_APP_PASSWORD=
GMAIL_RECEIVER=
ENVEOF
  chmod 600 "${INSTALL_DIR}/.env"
fi

echo "[6/6] Installing & enabling systemd service (${SERVICE_NAME}.service)..."
cat > "${SERVICE_FILE}" <<UNITEOF
[Unit]
Description=CoinDCX Box Bot 24/7 Headless v37 AutoTrade Daemon
After=network-online.target tinyproxy.service
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${INSTALL_DIR}
EnvironmentFile=${INSTALL_DIR}/.env
ExecStart=${INSTALL_DIR}/.venv/bin/python -u ${INSTALL_DIR}/signal_scanner.py --daemon --deployment main --direct-egress --interval 60
Restart=always
RestartSec=10
MemoryMax=550M
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
UNITEOF

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}"

if grep -q "^COINDCX_API_KEY=.\+" "${INSTALL_DIR}/.env" && [[ -f "${INSTALL_DIR}/credentials.json" ]]; then
  systemctl restart "${SERVICE_NAME}"
  echo "Service ${SERVICE_NAME} started!"
  echo "Tail logs with: sudo journalctl -u ${SERVICE_NAME} -f"
else
  echo ""
  echo "======================================================================"
  echo "Install complete! One final step to import your Streamlit Secrets:"
  echo "  1. Paste your Streamlit Cloud Secrets TOML into /tmp/secrets.toml:"
  echo "       nano /tmp/secrets.toml   (paste, then Ctrl+O, Enter, Ctrl+X)"
  echo "  2. Run:"
  echo "       sudo bash ${INSTALL_DIR}/scripts/install_gcp_daemon.sh --import-toml /tmp/secrets.toml"
  echo "  3. Verify live logs:"
  echo "       sudo journalctl -u ${SERVICE_NAME} -n 30 -f"
  echo "======================================================================"
fi
