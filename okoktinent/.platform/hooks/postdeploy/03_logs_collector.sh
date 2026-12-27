#!/usr/bin/env bash
# Collecteur de journaux (sans effet si LOKI_URL n'est pas definie). Ne fait jamais echouer le deploiement.
bash /var/app/current/infra/logs/collecteur/demarrer_collecteur.sh || echo "[journaux] AVERTISSEMENT : collecteur non gere." >&2
exit 0
