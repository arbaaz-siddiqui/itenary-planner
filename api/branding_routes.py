"""White-label branding: read from the company-data API, checked every 24 h.

Each client has its own deployment. At boot the chat API applies the last
saved branding at once, then calls COMPANY_DATA_URL with this deployment's
token (COMPANY_DATA_TOKEN, else BOOKING_TOKEN) and applies whatever changed:
name, logo, phone, email. The same check runs every BRANDING_REFRESH_HOURS
(default 24). A failed check keeps the last good details.

Public (anyone, the login page needs them):
    GET /branding           name, phone, email, whether there is a logo
    GET /branding/logo      the logo bytes, served from our own host

There is nothing to set in the admin panel: deploying with a client's token
is all it takes. A failed check is logged (branding_check_failed) and saved
in branding.last_error.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Response

import branding

from . import repository as repo

log = logging.getLogger("chat_api")

public_router = APIRouter(tags=["branding"])

# Called after the branding changes (the API rebuilds the agent so its prompt
# carries the new name and contact details).
on_change: list[Callable[[], None]] = []

_MEDIA = {
    "svg": "image/svg+xml",
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
}

# One check at a time (the boot check and the timer never overlap, but be safe).
_refresh_lock = threading.Lock()


def _changed() -> None:
    for fn in on_change:
        try:
            fn()
        except Exception as e:
            log.error("branding_on_change_failed: %s", e)


def load_saved() -> None:
    """Apply the last saved branding at boot, before the first check."""
    try:
        branding.set_current(branding.from_row(repo.load_branding()))
    except Exception as e:
        log.error("branding_load_failed: %s", e)


def refresh() -> dict[str, Any]:
    """Check the company-data API once and apply any change.

    Returns {"ok", "changed", "error"}. Never raises: the last good branding
    stays when the API is down, refuses the token or answers an empty profile.
    """
    url = branding.company_data_url()
    if not url:
        log.warning("branding_off: COMPANY_DATA_URL is not set; built-in branding shown")
        return {"ok": False, "changed": False, "error": "COMPANY_DATA_URL is not set"}
    with _refresh_lock:
        try:
            fresh = branding.fetch_company_data(url, branding.company_data_token())
        except branding.BrandingError as e:
            log.warning("branding_check_failed: %s", e)
            _try(repo.record_branding_error, url, str(e))
            return {"ok": False, "changed": False, "error": str(e)}
        except Exception as e:
            log.error("branding_check_crashed: %s", e)
            _try(repo.record_branding_error, url, f"Unexpected error ({type(e).__name__})")
            return {"ok": False, "changed": False, "error": "Unexpected error"}
        changed = fresh != branding.current()
        _try(
            repo.save_branding,
            source_url=url,
            company_name=fresh.company_name,
            logo_url=fresh.logo_url,
            phone=fresh.phone,
            email=fresh.email,
            logo_bytes=fresh.logo_bytes,
            logo_type=fresh.logo_type,
            changed=changed,
        )
        if changed:
            branding.set_current(fresh)
            _changed()
            log.info("branding_changed", extra={"company": fresh.company_name})
        return {"ok": True, "changed": changed, "error": ""}


def _try(fn: Callable[..., Any], *a: Any, **kw: Any) -> None:
    try:
        fn(*a, **kw)
    except Exception as e:
        log.error("branding_save_failed: %s", e)


async def refresh_loop() -> None:
    """Check now (in the background, not delaying boot), then every N hours."""
    while True:
        await asyncio.to_thread(refresh)
        await asyncio.sleep(branding.refresh_hours() * 3600)


# --------------------------------------------------------------------- public
@public_router.get("/branding")
def get_branding() -> dict[str, Any]:
    return branding.current().public()


@public_router.get("/branding/logo")
def get_logo() -> Response:
    b = branding.current()
    if not b.has_logo:
        raise HTTPException(status_code=404, detail="Not Found")
    return Response(
        content=b.logo_bytes,
        media_type=_MEDIA[b.logo_type],
        headers={
            # Requested as /branding/logo?v=<hash>, so a new logo is a new URL.
            "Cache-Control": "public, max-age=86400",
            # An SVG opened directly must not run script on our origin.
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
            "X-Content-Type-Options": "nosniff",
        },
    )
