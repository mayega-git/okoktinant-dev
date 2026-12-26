"""Redis event bus and synchronous /internal/* HTTP client."""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from django.conf import settings

from .internes import jeton_sortant

logger = logging.getLogger("okok.events")


def publish_domain_event(stream_name: str, payload: dict[str, Any]) -> bool:
    """Publish domain event onto Redis broker stream without failing caller on soft bus blip."""
    client = getattr(settings, "OKOK_REDIS_BROKER", None)
    if client is None:
        logger.debug("No Redis broker configured; skipping event %s", stream_name)
        return False
    try:
        encoded = {k: json.dumps(v) if isinstance(v, (dict, list)) else str(v) for k, v in payload.items()}
        client.xadd(stream_name, encoded, maxlen=50000, approximate=True)
        return True
    except Exception as exc:
        logger.error("Failed publishing event stream=%s err=%s", stream_name, exc)
        return False


def call_internal_service(
    url: str,
    *,
    method: str = "POST",
    payload: dict[str, Any] | None = None,
    correlation_id: str = "",
    timeout_sec: float = 2.5,
) -> tuple[int, dict[str, Any]]:
    """Invoke another microservice's /internal/* endpoint on backend_net."""
    headers = {
        "Content-Type": "application/json",
        "X-Internal-Service-Token": jeton_sortant(),
    }
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url=url, data=data, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8") if err.fp else "{}"
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"detail": raw}
        return err.code, parsed
    except Exception as exc:
        logger.error("Internal call failed url=%s err=%s", url, exc)
        return 503, {"detail": "Service interne indisponible."}
