#!/usr/bin/env bash
# Pulls latest `main` code onto the GCP VM and restarts the 24/7 daemon cleanly.
set -euo pipefail

INSTALL_DIR="/opt/coindcx-box-bot"
BRANCH="${1:-main}"

echo "[Update] Pulling latest origin/${BRANCH} into ${INSTALL_DIR}..."
git -C "${INSTALL_DIR}" fetch origin "${BRANCH}"
git -C "${INSTALL_DIR}" checkout "${BRANCH}"
git -C "${INSTALL_DIR}" reset --hard "origin/${BRANCH}"
"${INSTALL_DIR}/.venv/bin/pip" install --quiet -r "${INSTALL_DIR}/requirements-daemon.txt"
sudo systemctl restart coindcx-daemon
sleep 2
sudo systemctl status coindcx-daemon --no-pager -l | head -n 20
