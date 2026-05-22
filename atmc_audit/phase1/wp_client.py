"""
Read-only WordPress REST API client for ATMC Editorial Brain v1 — Phase 1.

Fetches all published posts with pagination.
Never writes, never publishes, never modifies.
"""

from __future__ import annotations

import logging
import time
from typing import Iterator

import requests
from requests.auth import HTTPBasicAuth

logger = logging.getLogger(__name__)

# WordPress REST API page size limit is 100.
_WP_PAGE_SIZE = 100

# Retry settings for transient 429 / 5xx errors.
_MAX_RETRIES = 3
_BACKOFF_BASE = 2  # seconds


class WordPressReadOnlyClient:
    """Thin read-only wrapper around the WordPress REST API /wp/v2/posts endpoint."""

    def __init__(self, site_url: str, username: str, app_password: str) -> None:
        self._base = site_url.rstrip("/")
        self._auth = HTTPBasicAuth(username, app_password)
        self._session = requests.Session()
        self._session.auth = self._auth
        self._session.headers.update({
            "User-Agent": "ATMC-Editorial-Brain/1.0 (Phase1-Audit; read-only)",
            "Accept": "application/json",
        })

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def iter_published_posts(self, max_posts: int | None = None) -> Iterator[dict]:
        """
        Yield raw WordPress post dicts for every published post.

        Paginates automatically. Respects max_posts if set.
        Raises on unrecoverable errors.
        """
        fetched = 0
        page = 1

        while True:
            batch = self._fetch_page(page)
            if not batch:
                break

            for post in batch:
                yield post
                fetched += 1
                if max_posts and fetched >= max_posts:
                    logger.info("Reached max_posts limit (%d). Stopping fetch.", max_posts)
                    return

            if len(batch) < _WP_PAGE_SIZE:
                # Last page — no more results.
                break

            page += 1

        logger.info("Fetched %d published posts total.", fetched)

    def fetch_post_by_id(self, post_id: int) -> dict:
        url = f"{self._base}/wp-json/wp/v2/posts/{post_id}"
        return self._get(url)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _fetch_page(self, page: int) -> list[dict]:
        url = f"{self._base}/wp-json/wp/v2/posts"
        params = {
            "status": "publish",
            "per_page": _WP_PAGE_SIZE,
            "page": page,
            # Request only the fields we need to keep payload small.
            "_fields": (
                "id,link,slug,title,excerpt,date,date_gmt,"
                "modified,modified_gmt,status,content,"
                "categories,tags,yoast_head_json,rank_math"
            ),
        }
        logger.debug("Fetching page %d from %s", page, url)
        response = self._get(url, params=params)
        return response if isinstance(response, list) else []

    def _get(self, url: str, params: dict | None = None) -> list | dict:
        last_exc: Exception | None = None
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                resp = self._session.get(url, params=params, timeout=30)

                if resp.status_code == 400 and "rest_post_invalid_page_number" in resp.text:
                    # Past the last page — normal termination condition.
                    return []

                if resp.status_code in (401, 403):
                    raise AuthenticationError(
                        f"WordPress auth failed ({resp.status_code}). "
                        "Check WP_USERNAME and WP_APP_PASSWORD in your .env file."
                    )

                if resp.status_code == 404:
                    raise NotFoundError(f"WordPress endpoint not found: {url}")

                if resp.status_code == 429 or resp.status_code >= 500:
                    wait = _BACKOFF_BASE ** attempt
                    logger.warning(
                        "HTTP %d on attempt %d/%d. Retrying in %ds.",
                        resp.status_code, attempt, _MAX_RETRIES, wait,
                    )
                    time.sleep(wait)
                    last_exc = WordPressAPIError(f"HTTP {resp.status_code}")
                    continue

                resp.raise_for_status()
                return resp.json()

            except (requests.ConnectionError, requests.Timeout) as exc:
                wait = _BACKOFF_BASE ** attempt
                logger.warning(
                    "Network error on attempt %d/%d: %s. Retrying in %ds.",
                    attempt, _MAX_RETRIES, exc, wait,
                )
                time.sleep(wait)
                last_exc = exc

        raise WordPressAPIError(
            f"Failed after {_MAX_RETRIES} attempts: {last_exc}"
        ) from last_exc


# ------------------------------------------------------------------
# Exceptions
# ------------------------------------------------------------------

class WordPressAPIError(Exception):
    pass

class AuthenticationError(WordPressAPIError):
    pass

class NotFoundError(WordPressAPIError):
    pass
