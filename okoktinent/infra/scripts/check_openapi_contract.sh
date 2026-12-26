#!/usr/bin/env bash
# Verifie localement le contrat OpenAPI des 5 microservices (aucune base ni Docker requis).
# Usage : PYTHON=/chemin/venv/bin/python ./infra/scripts/check_openapi_contract.sh
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="${PYTHON:-python3}"
fail=0

for svc in auth boutique paiement livraison notification; do
  out=$(cd "$ROOT/services/$svc" && env PYTHONPATH="$ROOT/shared:." DJANGO_SETTINGS_MODULE=config.settings \
    DJANGO_ENV=test USE_SQLITE_FOR_TESTS=1 "DJANGO_SECRET_KEY_$(echo "$svc" | tr a-z A-Z)=$(printf 'a%.0s' {1..60})" \
    "$PY" - <<'PYEOF' 2>/dev/null
import json, re
import django
django.setup()
from drf_spectacular.generators import SchemaGenerator

# Actions legitimes sans corps de requete.
NO_BODY = ("/rotate", "/totp/reset", "/encaisser-especes", "/accepter", "/lire", "/internal/")
schema = SchemaGenerator().get_schema(request=None, public=True)
ops = [(p, m, o) for p, v in schema["paths"].items() for m, o in v.items() if isinstance(o, dict)]
sans_cle = [p for p, _, o in ops if "AppKeyAuth" not in str(o.get("security")) and not p.startswith("/api/v1/webhooks")]
sans_corps = [p for p, m, o in ops if m in ("post", "put", "patch") and "requestBody" not in o and not any(x in p for x in NO_BODY)]
sans_resume = [p for p, _, o in ops if not o.get("summary")]
codes = re.findall(r"UC-\d|B-\d", json.dumps(schema))
print(len(ops), len(sans_cle), len(sans_corps), len(sans_resume), len(codes))
PYEOF
  )
  read -r n cle corps resume codes <<<"$out"
  if [ -z "${n:-}" ]; then echo "FAIL $svc : generation du schema impossible"; fail=1; continue; fi
  if [ "$cle" = 0 ] && [ "$corps" = 0 ] && [ "$resume" = 0 ] && [ "$codes" = 0 ]; then
    echo "OK   $svc : $n operations"
  else
    echo "FAIL $svc : sans AppKeyAuth=$cle, ecritures sans corps=$corps, sans resume=$resume, codes UC/B=$codes"; fail=1
  fi
done
exit $fail
