#!/usr/bin/env bash
# Usage: classify_changes.sh <base-commit> <head-commit>
# Affiche UNE ligne de mots separes par des espaces :
#  - none     : seulement documentation / Jenkinsfile / Makefile / scripts de test / pile de supervision -> rien a deployer
#  - full     : infra, shared, compose, hooks EB ou fichier inconnu modifies -> deploiement Elastic Beanstalk complet
#  - <nom>... : microservices dont le dossier services/<nom>/ a change -> deploiement cible
#  - frontend : le dossier frontend/ a change -> construction et publication de l'application Angular seule
# "frontend" peut accompagner "full" ou des microservices (ex: "auth frontend", "full frontend").
set -euo pipefail

BASE="${1:?commit de base requis}"
HEAD="${2:?commit cible requis}"
SERVICES="auth boutique paiement livraison notification"

full=0
frontend=0
declare -A touched=()

while IFS= read -r f; do
  [ -z "$f" ] && continue
  case "$f" in
    okoktinent/services/*/*)
      svc="${f#okoktinent/services/}"; svc="${svc%%/*}"
      case " $SERVICES " in
        *" $svc "*) touched[$svc]=1 ;;
        *) full=1 ;;
      esac ;;
    okoktinent/Jenkinsfile|okoktinent/Makefile|okoktinent/README.md|okoktinent/FRONTEND_GUIDE.md|okoktinent/infra/scripts/*) ;;
    # Pile de supervision : installee a la main sur un autre serveur, rien a deployer sur EB.
    okoktinent/infra/logs/README.md|okoktinent/infra/logs/serveur/*) ;;
    okoktinent/*) full=1 ;;
    frontend/*) frontend=1 ;;
    *) ;;
  esac
done < <(git diff --name-only "$BASE" "$HEAD")

out=""
if [ "$full" = 1 ]; then
  out="full"
else
  for s in $SERVICES; do [ -n "${touched[$s]:-}" ] && out="$out $s"; done
  out="${out# }"
fi
[ "$frontend" = 1 ] && out="${out:+$out }frontend"
echo "${out:-none}"
