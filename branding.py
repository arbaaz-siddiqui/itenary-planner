"""White-label branding: whose name, logo and contact details the app shows.

The client's company-data API (``/api/member/v1/company-data``, called with
the agent's Bearer token) answers::

    {"statusCode": 200, "result": {"website": "Gujjutours", "logo": "https://...svg",
                                   "mobile": "+91 ...", "email": "booking@..."}}

Each client of the platform gets its own deployment. That deployment's
token (COMPANY_DATA_TOKEN, else BOOKING_TOKEN) decides whose profile the API
returns, so deploying for a new client is only a matter of setting its token.
COMPANY_DATA_URL (required to turn this on) says where to ask. The chat API
calls `fetch_company_data` at boot and every
BRANDING_REFRESH_HOURS (default 24), saves the last good answer in Postgres
(table ``branding``) and calls `set_current`. Everything that shows the
brand reads `current()`: the web logo (served from our own host, so a CDN outage cannot
blank it), the itinerary PDF header, the agent's contact details and its name.

Nothing set = `DEFAULT`, which is exactly what the app showed before.

This module sits low in the import order (standard library + requests only),
so `rules.py`, `itinerary_pdf.py` and `agent.py` may import it.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import os
import re
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import requests

_log = logging.getLogger(__name__)

DEFAULT_NAME = "GujjuTours"


def company_data_url() -> str:
    """Where this deployment reads its company profile: COMPANY_DATA_URL.

    No URL is written in the code; each deployment sets its own. Unset (or
    "off") = no check, and the built-in GujjuTours branding is shown.
    """
    url = (os.environ.get("COMPANY_DATA_URL") or "").strip()
    return "" if url.lower() in ("off", "none", "0") else url


def company_data_token() -> str:
    """The token sent to the company-data URL: this deployment's supplier token."""
    return (os.environ.get("COMPANY_DATA_TOKEN") or os.environ.get("BOOKING_TOKEN") or "").strip()


def refresh_hours() -> float:
    try:
        return max(1.0, float(os.environ.get("BRANDING_REFRESH_HOURS", "24")))
    except ValueError:
        return 24.0

LOGO_MAX_BYTES = 1_000_000
LOGO_TYPES = {
    "image/svg+xml": "svg",
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}
TIMEOUT_SECS = 10.0


class BrandingError(Exception):
    """The company-data URL or its logo could not be used; `str()` says why."""


@dataclass(frozen=True)
class Branding:
    company_name: str = DEFAULT_NAME
    logo_url: str = ""  # where the logo was downloaded from
    phone: str = ""
    email: str = ""
    logo_bytes: bytes = field(default=b"", repr=False)
    logo_type: str = ""  # one of LOGO_TYPES' values, "" when no logo

    @property
    def has_logo(self) -> bool:
        return bool(self.logo_bytes and self.logo_type)

    @property
    def logo_version(self) -> str:
        """Short hash of the logo, so browsers fetch a changed logo at once."""
        return hashlib.sha256(self.logo_bytes).hexdigest()[:12] if self.has_logo else ""

    @property
    def is_default_brand(self) -> bool:
        """True while the brand is still GujjuTours (spelling and spaces aside).

        The PDF keeps the designed GujjuTours letterhead banners for it, and
        draws a plain header from the logo for any other company.
        """
        return _norm(self.company_name) == _norm(DEFAULT_NAME)

    def public(self) -> dict[str, Any]:
        """What any visitor may see (the login page shows the logo)."""
        return {
            "company_name": self.company_name,
            "phone": self.phone,
            "email": self.email,
            "has_logo": self.has_logo,
            "logo_version": self.logo_version,
            "is_default": self == DEFAULT,
        }


DEFAULT = Branding()

_lock = threading.Lock()
_current: Branding = DEFAULT


def current() -> Branding:
    return _current


def set_current(b: Branding | None) -> None:
    global _current
    with _lock:
        _current = b or DEFAULT


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# --------------------------------------------------------------------- fetch
def _check_url(url: str) -> str:
    """https only, and never a private or loopback host.

    The URL comes from configuration and the logo URL from the API's answer;
    the server calls both, so without the host check a bad value could make
    it read internal services (Railway's private
    network, the metadata endpoint).
    """
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise BrandingError("The URL must start with https://")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443)
    except OSError:
        raise BrandingError(f"Could not find the server {parsed.hostname}") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise BrandingError("That address is on a private network and cannot be used")
    return url


def _clean(value: Any, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def fetch_logo(url: str) -> tuple[bytes, str]:
    """Download a logo; returns (bytes, type). Raises BrandingError."""
    url = _check_url(url)
    try:
        resp = requests.get(url, timeout=TIMEOUT_SECS, stream=True, allow_redirects=False)
    except requests.RequestException as e:
        raise BrandingError(f"Could not download the logo ({type(e).__name__})") from None
    with resp:
        if resp.status_code != 200:
            raise BrandingError(f"The logo URL answered HTTP {resp.status_code}")
        body = b""
        for chunk in resp.iter_content(64 * 1024):
            body += chunk
            if len(body) > LOGO_MAX_BYTES:
                raise BrandingError("The logo is larger than 1 MB")
    ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    kind = LOGO_TYPES.get(ctype) or _sniff(body)
    if not kind or kind != (_sniff(body) or kind):
        raise BrandingError("The logo is not an SVG, PNG, JPG or WebP image")
    return body, kind


def _sniff(body: bytes) -> str:
    head = body[:512].lstrip()
    if head.startswith(b"\x89PNG"):
        return "png"
    if head.startswith(b"\xff\xd8"):
        return "jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if b"<svg" in head.lower() or (head.startswith(b"<?xml") and b"<svg" in body[:4096].lower()):
        return "svg"
    return ""


def fetch_company_data(url: str, token: str) -> Branding:
    """Call the company-data URL and build a Branding (logo downloaded).

    Raises BrandingError with a message fit for the logs.
    """
    url = _check_url(url)
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token.strip()}"
    try:
        resp = requests.get(url, headers=headers, timeout=TIMEOUT_SECS, allow_redirects=False)
    except requests.RequestException as e:
        raise BrandingError(f"Could not reach the URL ({type(e).__name__})") from None
    if resp.status_code in (401, 403):
        raise BrandingError(
            f"The URL refused the token (HTTP {resp.status_code}). Check the token "
            "has access to company data."
        )
    if resp.status_code != 200:
        raise BrandingError(f"The URL answered HTTP {resp.status_code}")
    try:
        body = resp.json()
    except ValueError:
        raise BrandingError("The URL did not answer with JSON") from None
    result = body.get("result") if isinstance(body, dict) else None
    if not isinstance(result, dict):
        raise BrandingError("The answer has no company data (no 'result')")

    name = _clean(result.get("website") or result.get("companyName") or result.get("name"), 80)
    phone = _clean(result.get("mobile") or result.get("phone"), 40)
    email = _clean(result.get("email"), 120)
    logo_url = _clean(result.get("logo"), 1000)
    if not any((name, phone, email, logo_url)):
        raise BrandingError(
            "The company profile is empty (no name, logo, mobile or email). Fill it "
            "in on the supplier side, then fetch again."
        )
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise BrandingError(f"The email {email!r} does not look like an email address")
    logo_bytes, logo_type = fetch_logo(logo_url) if logo_url else (b"", "")
    return Branding(
        company_name=name or DEFAULT_NAME,
        logo_url=logo_url,
        phone=phone,
        email=email,
        logo_bytes=logo_bytes,
        logo_type=logo_type,
    )


# ------------------------------------------------------- other processes
# The chat API keeps the last good answer in Postgres (api/branding_routes.py).
# WhatsApp, voice and Streamlit run as their own services without that table,
# so they fetch into memory with the same rules: at start, then every
# refresh_hours(); a failed check keeps what they had.
_listeners: list[Callable[[], None]] = []
_auto_started = False


def on_change(fn: Callable[[], None]) -> None:
    """Run `fn` after the in-memory branding changes (e.g. drop a cached agent)."""
    _listeners.append(fn)


def refresh_once() -> bool:
    """Fetch now; apply and notify listeners on a change. True when changed."""
    url = company_data_url()
    if not url:
        _log.warning("branding_off: COMPANY_DATA_URL is not set; built-in branding shown")
        return False
    try:
        fresh = fetch_company_data(url, company_data_token())
    except BrandingError as e:
        _log.warning("branding_check_failed: %s", e)
        return False
    except Exception as e:
        _log.error("branding_check_crashed: %s", e)
        return False
    if fresh == current():
        return False
    set_current(fresh)
    _log.info("branding_changed: %s", fresh.company_name)
    for fn in list(_listeners):
        try:
            fn()
        except Exception as e:
            _log.error("branding_listener_failed: %s", e)
    return True


def start_auto_refresh(*, wait_first: float = 5.0) -> None:
    """Check in a daemon thread now and every refresh_hours(); idempotent.

    Waits up to `wait_first` seconds for the first answer so the first
    greeting or page already carries the company's name.
    """
    global _auto_started
    with _lock:
        if _auto_started:
            return
        _auto_started = True
    first = threading.Event()

    def loop() -> None:
        while True:
            refresh_once()
            first.set()
            time.sleep(refresh_hours() * 3600)

    threading.Thread(target=loop, name="branding-refresh", daemon=True).start()
    first.wait(wait_first)


def spoken_name() -> str:
    """The company name as a voice agent should say it ("Gujju Tours")."""
    b = current()
    return "Gujju Tours" if b.is_default_brand else b.company_name


def from_row(row: dict[str, Any] | None) -> Branding:
    """Branding from a `branding` table row (None or empty = DEFAULT)."""
    if not row or not row.get("company_name"):
        return DEFAULT
    return Branding(
        company_name=row["company_name"],
        logo_url=row.get("logo_url") or "",
        phone=row.get("phone") or "",
        email=row.get("email") or "",
        logo_bytes=bytes(row.get("logo_bytes") or b""),
        logo_type=row.get("logo_type") or "",
    )


__all__ = [
    "DEFAULT",
    "DEFAULT_NAME",
    "Branding",
    "BrandingError",
    "company_data_token",
    "company_data_url",
    "current",
    "fetch_company_data",
    "fetch_logo",
    "from_row",
    "on_change",
    "refresh_hours",
    "refresh_once",
    "set_current",
    "spoken_name",
    "start_auto_refresh",
]
