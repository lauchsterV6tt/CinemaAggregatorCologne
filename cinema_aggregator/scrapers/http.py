"""Fetching helpers shared by scrapers."""

from __future__ import annotations

import requests

USER_AGENT = (
    "cinema-aggregator/0.1 (+https://example.com; static listing aggregator)"
)
TIMEOUT = 20.0


def fetch_html(url: str, session: requests.Session | None = None) -> str:
    """GET a page and return its decoded HTML, raising on HTTP/transport errors."""
    http = session or requests.Session()
    response = http.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
    response.raise_for_status()
    response.encoding = response.encoding or "utf-8"
    return response.text


def post_json(url: str, payload: dict, session: requests.Session | None = None) -> dict:
    """POST a JSON document and return the decoded response, raising on
    HTTP/transport errors."""
    http = session or requests.Session()
    response = http.post(
        url,
        json=payload,
        headers={"User-Agent": USER_AGENT, "Origin": url},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()
