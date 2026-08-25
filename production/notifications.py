"""Best-effort approval notifications; delivery never triggers an AWS action."""
from __future__ import annotations
import logging
import httpx
from .config import settings

log = logging.getLogger(__name__)

def send_approval(resource_id: str, owner: str, reason: str, savings: float) -> str:
    message = f"FinOps approval required for {resource_id} ({owner}): {reason}. Estimated monthly savings: ${savings:.2f}."
    if not settings.slack_webhook_url:
        log.info("notification_not_configured: %s", message)
        return "not_configured"
    try:
        response = httpx.post(settings.slack_webhook_url, json={"text": message}, timeout=5)
        response.raise_for_status()
        return "slack"
    except httpx.HTTPError:
        log.exception("approval_notification_failed")
        return "failed"
