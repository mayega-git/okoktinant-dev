#!/usr/bin/env bash
# Installe (ou met a jour) le timer systemd des alertes e-mail. Rejouable a chaque deploiement.
# Le script relit le .env a chaque passage : aucun confighook n'est necessaire.
set -euo pipefail

UNIT_DIR="${UNIT_DIR:-/etc/systemd/system}"

cat > "$UNIT_DIR/okok-alerts.service" <<'UNIT'
[Unit]
Description=OkokTinent : controles de sante et alertes e-mail
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/env python3 /var/app/current/infra/alerts/alertes.py
TimeoutStartSec=4min
UNIT

cat > "$UNIT_DIR/okok-alerts.timer" <<'UNIT'
[Unit]
Description=OkokTinent : controles toutes les 5 minutes

[Timer]
OnBootSec=10min
OnCalendar=*:0/5

[Install]
WantedBy=timers.target
UNIT

chmod 644 "$UNIT_DIR/okok-alerts.service" "$UNIT_DIR/okok-alerts.timer"
systemctl daemon-reload
systemctl enable --now okok-alerts.timer
systemctl restart okok-alerts.timer
echo "[postdeploy] Alertes installees (okok-alerts.timer)."
