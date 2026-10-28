"""Tell the host that their visitor has arrived, through an incoming-webhook URL (Slack, Microsoft Teams, Discord, or your own).

Off unless HOST_NOTIFY_WEBHOOK_URL is set in .env. The message is sent in a background thread, once, right after the visitor is
stored, so a slow or broken webhook can never delay or lose the visitor record. Failures are only logged.

PRIVACY: this sends the visitor's name, purpose and the host's name to that chat service. Only enable it for a service your company
already uses and has approved, and mention it in the entrance privacy notice.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import urllib.error
import urllib.request
from typing import Callable

logger = logging.getLogger(__name__)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _clean(text: str | None, limit: int) -> str:
    return _CONTROL.sub(" ", text or "").strip()[:limit]


def url_problem(url: str) -> str | None:
    """None if the webhook URL is acceptable. https only (plain http only for the same machine, for testing)."""
    if not url:
        return None
    if url.startswith("https://") or url.startswith("http://127.0.0.1") or url.startswith("http://localhost"):
        return None
    return "HOST_NOTIFY_WEBHOOK_URL must start with https://"


def build_message(name: str | None, host: str | None, purpose: str | None) -> str:
    who = _clean(name, 80) or "A visitor"
    msg = f"Visitor at the entrance: {who} is here to meet {_clean(host, 80)}."
    if purpose:
        msg += f" Purpose: {_clean(purpose, 200)}."
    return msg


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):      # a webhook that redirects is refused, not followed
        return None


def _post(url: str, payload: dict, timeout_s: float = 5.0) -> None:
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout_s) as r:
        r.read(256)


def notify_host(url: str, name: str | None, host: str | None, purpose: str | None,
                sender: Callable[[str, dict], None] | None = None) -> threading.Thread | None:
    """Start the notification in the background. Returns the thread (None when nothing is sent)."""
    if not url or not (host or "").strip() or url_problem(url):
        return None
    msg = build_message(name, host, purpose)
    payload = {"text": msg, "content": msg}           # "text": Slack and Teams, "content": Discord

    def run() -> None:
        try:
            (sender or _post)(url, payload)
            logger.info("HOST_NOTIFIED host=%s", _clean(host, 80))
        except (urllib.error.URLError, OSError, ValueError) as e:
            logger.warning("HOST_NOTIFY_FAILED %s (the visitor is safely stored)", e)
        except Exception:                              # noqa: BLE001
            logger.exception("HOST_NOTIFY_FAILED (the visitor is safely stored)")

    t = threading.Thread(target=run, name="host-notify", daemon=True)
    t.start()
    return t
