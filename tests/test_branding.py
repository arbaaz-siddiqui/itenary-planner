"""White-label branding: fetch from the company-data URL, apply, use everywhere.

The admin enters the client's company-data URL in the admin panel; the logo,
name, phone and email it returns replace GujjuTours across the app. These
tests need no network (requests is mocked with `responses`) and no database
(the repository is monkeypatched).
"""

from __future__ import annotations

import socket

import pytest
import responses
from fastapi import FastAPI
from fastapi.testclient import TestClient

import branding

URL = "https://api.example-travel.com/api/member/v1/company-data"
LOGO = "https://cdn.example-travel.com/logo.svg"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="30"><rect width="120" height="30" fill="#e8503a"/></svg>'


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch):
    """Every host resolves to a public address (the private-host check runs)."""
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port, *a, **k: [(2, 1, 6, "", ("93.184.216.34", port))]
    )
    yield
    branding.set_current(None)


def _company(result: dict, status: int = 200) -> None:
    responses.add(responses.GET, URL, json={"statusCode": status, "result": result}, status=status)


FULL = {"website": "Acme Holidays", "logo": LOGO, "mobile": "+91 98000 00000", "email": "hi@acme.example"}


# ------------------------------------------------------------------- fetch
@responses.activate
def test_fetch_reads_name_contact_and_downloads_the_logo():
    _company(FULL)
    responses.add(responses.GET, LOGO, body=SVG, content_type="image/svg+xml")
    b = branding.fetch_company_data(URL, "tok")
    assert (b.company_name, b.phone, b.email) == ("Acme Holidays", "+91 98000 00000", "hi@acme.example")
    assert b.has_logo and b.logo_type == "svg" and b.logo_bytes == SVG
    assert responses.calls[0].request.headers["Authorization"] == "Bearer tok"


@responses.activate
def test_logo_served_as_octet_stream_is_recognised_by_its_content():
    _company(FULL)
    responses.add(responses.GET, LOGO, body=SVG, content_type="binary/octet-stream")
    assert branding.fetch_company_data(URL, "tok").logo_type == "svg"


@responses.activate
def test_empty_profile_is_refused_with_a_reason():
    """GT-021's first token answered all nulls; that must not blank the brand."""
    _company({"website": None, "logo": None, "mobile": None, "email": None})
    with pytest.raises(branding.BrandingError, match="empty"):
        branding.fetch_company_data(URL, "tok")


@responses.activate
def test_refused_token_says_so():
    responses.add(responses.GET, URL, json={"message": "You cannot consume this service"}, status=403)
    with pytest.raises(branding.BrandingError, match="refused the token"):
        branding.fetch_company_data(URL, "tok")


@responses.activate
def test_logo_that_is_not_an_image_is_refused():
    _company(FULL)
    responses.add(responses.GET, LOGO, body=b"<html>not found</html>", content_type="text/html")
    with pytest.raises(branding.BrandingError, match="not an SVG"):
        branding.fetch_company_data(URL, "tok")


@responses.activate
def test_logo_over_1_mb_is_refused():
    _company(FULL)
    responses.add(responses.GET, LOGO, body=b"\x89PNG" + b"0" * 1_100_000, content_type="image/png")
    with pytest.raises(branding.BrandingError, match="1 MB"):
        branding.fetch_company_data(URL, "tok")


def test_plain_http_is_refused():
    with pytest.raises(branding.BrandingError, match="https"):
        branding.fetch_company_data("http://api.example-travel.com/x", "tok")


def test_private_network_hosts_are_refused(monkeypatch):
    """The server makes the call, so the form must not reach internal services."""
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.0.0.5", 443))])
    with pytest.raises(branding.BrandingError, match="private"):
        branding.fetch_company_data("https://postgres.railway.internal/x", "tok")


# ------------------------------------------------------------- used where
ACME = branding.Branding(company_name="Acme Holidays", phone="+91 98000 00000", email="hi@acme.example",
                         logo_bytes=SVG, logo_type="svg", logo_url=LOGO)


def test_default_brand_changes_nothing():
    from agent import _brand_lines

    assert branding.current() == branding.DEFAULT
    assert _brand_lines() == []
    assert branding.DEFAULT.is_default_brand
    assert branding.Branding(company_name="Gujjutours").is_default_brand


def test_agent_prompt_carries_the_company_and_its_contact():
    from agent import load_system_prompt

    branding.set_current(ACME)
    prompt = load_system_prompt(surface="streamlit")
    assert "You work for Acme Holidays" in prompt
    assert "+91 98000 00000 and hi@acme.example" in prompt


def test_handoff_contact_and_off_topic_reply_use_the_brand():
    import rules

    assert "Gujju Tours" in rules.injection_reply()
    branding.set_current(ACME)
    assert rules.get_handoff_contact()["phone"] == "+91 98000 00000"
    assert rules.get_handoff_contact()["email"] == "hi@acme.example"
    assert "Acme Holidays trip planner" in rules.injection_reply()


def _pdf_text_and_images():
    import pymupdf

    import itinerary_pdf

    doc = itinerary_pdf.itinerary_doc_from_dict({"title": "Dubai trip", "destination": "Dubai"})
    page = pymupdf.open(stream=itinerary_pdf.build_itinerary_pdf(doc), filetype="pdf")[0]
    return page.get_text(), len(page.get_images())


def test_pdf_keeps_the_gujjutours_letterhead_by_default():
    text, images = _pdf_text_and_images()
    assert images >= 2  # header and footer banners
    assert "Acme" not in text


def test_pdf_uses_the_api_logo_for_gujjutours_too():
    """Once the API answered, the PDF shows its logo and contact, not the banners."""
    branding.set_current(branding.Branding(company_name="Gujjutours", phone="+91 9875095616",
                                           email="booking@gujjutours.com", logo_bytes=SVG, logo_type="svg"))
    text, images = _pdf_text_and_images()
    assert images == 0 and "+91 9875095616" in text


def test_spoken_name_keeps_the_two_word_form_for_gujjutours():
    assert branding.spoken_name() == "Gujju Tours"
    branding.set_current(branding.Branding(company_name="Gujjutours"))
    assert branding.spoken_name() == "Gujju Tours"
    branding.set_current(ACME)
    assert branding.spoken_name() == "Acme Holidays"


@responses.activate
def test_other_services_refresh_in_memory_and_notify(monkeypatch):
    monkeypatch.setenv("COMPANY_DATA_URL", URL)
    monkeypatch.setenv("BOOKING_TOKEN", "tok")
    calls = []
    monkeypatch.setattr(branding, "_listeners", [lambda: calls.append(1)])
    _company(FULL)
    responses.add(responses.GET, LOGO, body=SVG, content_type="image/svg+xml")
    assert branding.refresh_once() is True and calls == [1]
    assert branding.current().company_name == "Acme Holidays"
    _company(FULL)
    responses.add(responses.GET, LOGO, body=SVG, content_type="image/svg+xml")
    assert branding.refresh_once() is False and calls == [1]  # unchanged


def test_pdf_draws_another_company_from_its_branding():
    branding.set_current(ACME)
    text, images = _pdf_text_and_images()
    assert images == 0  # no GujjuTours banners
    assert "+91 98000 00000" in text and "Acme Holidays" in text


# ------------------------------------------------------------------- API
class _Store:
    """Stands in for the branding table."""

    def __init__(self, row=None):
        self.row = row
        self.errors: list[str] = []

    def load(self):
        return self.row

    def save(self, *, changed, **kw):
        prev = self.row or {}
        self.row = {**kw, "checked_at": None, "last_error": "",
                    "changed_at": "now" if changed else prev.get("changed_at")}

    def error(self, url, msg):
        self.errors.append(msg)
        self.row = {**(self.row or {}), "last_error": msg}


def _client(monkeypatch, *, store=None):
    from api import branding_routes

    store = store or _Store()
    monkeypatch.setattr(branding_routes.repo, "load_branding", store.load)
    monkeypatch.setattr(branding_routes.repo, "save_branding", store.save)
    monkeypatch.setattr(branding_routes.repo, "record_branding_error", store.error)
    monkeypatch.setattr(branding_routes, "on_change", [])
    monkeypatch.setenv("COMPANY_DATA_URL", URL)
    monkeypatch.setenv("BOOKING_TOKEN", "deployment-token")
    app = FastAPI()
    app.include_router(branding_routes.public_router)
    return TestClient(app), store


def test_url_and_token_come_from_the_deployment(monkeypatch):
    monkeypatch.delenv("COMPANY_DATA_URL")
    assert branding.company_data_url() == ""  # no URL in the code: unset = off
    monkeypatch.setenv("COMPANY_DATA_URL", f"  {URL} ")
    assert branding.company_data_url() == URL
    monkeypatch.setenv("COMPANY_DATA_URL", "off")
    assert branding.company_data_url() == ""
    monkeypatch.setenv("BOOKING_TOKEN", "booking")
    assert branding.company_data_token() == "booking"
    monkeypatch.setenv("COMPANY_DATA_TOKEN", "own")
    assert branding.company_data_token() == "own"
    monkeypatch.setenv("BRANDING_REFRESH_HOURS", "0.1")
    assert branding.refresh_hours() == 1.0  # never hammer the API


def test_public_branding_needs_no_sign_in(monkeypatch):
    client, _ = _client(monkeypatch)
    r = client.get("/branding")
    assert r.status_code == 200 and r.json()["company_name"] == "GujjuTours"
    assert r.json()["is_default"] is True
    assert client.get("/branding/logo").status_code == 404


@responses.activate
def test_check_applies_the_company_and_serves_its_logo(monkeypatch):
    from api import branding_routes

    client, store = _client(monkeypatch)
    changed = []
    branding_routes.on_change.append(lambda: changed.append(1))
    _company(FULL)
    responses.add(responses.GET, LOGO, body=SVG, content_type="image/svg+xml")

    assert branding_routes.refresh() == {"ok": True, "changed": True, "error": ""}
    assert responses.calls[0].request.headers["Authorization"] == "Bearer deployment-token"
    assert changed == [1] and store.row["company_name"] == "Acme Holidays"

    r = client.get("/branding")
    assert "deployment-token" not in r.text
    pub = r.json()
    assert pub["company_name"] == "Acme Holidays" and pub["has_logo"]
    logo = client.get(f"/branding/logo?v={pub['logo_version']}")
    assert logo.content == SVG and logo.headers["content-type"] == "image/svg+xml"
    assert "sandbox" in logo.headers["content-security-policy"]


@responses.activate
def test_unchanged_check_rebuilds_nothing(monkeypatch):
    from api import branding_routes

    _client(monkeypatch)
    branding.set_current(ACME)
    calls = []
    branding_routes.on_change.append(lambda: calls.append(1))
    _company(FULL)
    responses.add(responses.GET, LOGO, body=SVG, content_type="image/svg+xml")
    assert branding_routes.refresh() == {"ok": True, "changed": False, "error": ""}
    assert calls == []


@responses.activate
def test_new_phone_number_is_picked_up(monkeypatch):
    from api import branding_routes

    _client(monkeypatch)
    branding.set_current(ACME)
    _company({**FULL, "mobile": "+91 90000 11111"})
    responses.add(responses.GET, LOGO, body=SVG, content_type="image/svg+xml")
    assert branding_routes.refresh()["changed"] is True
    assert branding.current().phone == "+91 90000 11111"


@responses.activate
def test_failed_check_keeps_the_last_good_brand(monkeypatch):
    from api import branding_routes

    _, store = _client(monkeypatch)
    branding.set_current(ACME)
    _company({"website": None, "logo": None, "mobile": None, "email": None})
    result = branding_routes.refresh()
    assert result["ok"] is False and "empty" in result["error"]
    assert branding.current() == ACME
    assert "empty" in store.row["last_error"]


def test_saved_branding_applies_at_boot(monkeypatch):
    from api import branding_routes

    row = {"company_name": "Acme Holidays", "phone": "+91 98000 00000", "email": "hi@acme.example",
           "logo_url": LOGO, "logo_bytes": SVG, "logo_type": "svg"}
    _client(monkeypatch, store=_Store(row))
    branding_routes.load_saved()
    assert branding.current() == ACME


def test_check_is_skipped_when_turned_off(monkeypatch):
    from api import branding_routes

    _client(monkeypatch)
    monkeypatch.setenv("COMPANY_DATA_URL", "off")
    assert branding_routes.refresh()["ok"] is False
    assert branding.current() == branding.DEFAULT
