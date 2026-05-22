"""
Normalizes raw WordPress REST API post dicts into the ATMC shared state structure.

Handles Yoast SEO, Rank Math, and plain WordPress fields.
Strips HTML to extract clean text and word count.
Read-only — no side effects.
"""

from __future__ import annotations

import html
import re

from bs4 import BeautifulSoup


# ---------------------------------------------------------------------------
# HTML → text helpers
# ---------------------------------------------------------------------------

def _strip_html(raw: str) -> str:
    """Return plain text from an HTML string. Preserves heading structure markers."""
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "lxml")
    # Replace block elements with newlines so sentences don't run together.
    for tag in soup.find_all(["p", "h1", "h2", "h3", "h4", "li", "br"]):
        tag.insert_before("\n")
    text = soup.get_text(separator=" ")
    text = html.unescape(text)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _word_count(text: str) -> int:
    if not text:
        return 0
    return len(re.findall(r"\b\w+\b", text))


# ---------------------------------------------------------------------------
# SEO meta extraction
# ---------------------------------------------------------------------------

def _extract_seo_meta(post: dict) -> tuple[str, str]:
    """
    Return (meta_title, meta_description) from Yoast or Rank Math fields.
    Falls back to empty strings if neither plugin is present.
    """
    # --- Yoast SEO: exposed as yoast_head_json by the Yoast REST API feature ---
    yoast = post.get("yoast_head_json") or {}
    if yoast:
        title = yoast.get("title") or ""
        desc = yoast.get("description") or ""
        if title or desc:
            return title, desc

    # --- Rank Math: exposed under meta.rank_math_title / rank_math_description
    #     when registered with show_in_rest=true ---
    meta = post.get("meta") or {}
    rm_title = meta.get("rank_math_title") or ""
    rm_desc = meta.get("rank_math_description") or ""
    if rm_title or rm_desc:
        return rm_title, rm_desc

    # --- Rank Math sometimes nested under post["rank_math"] ---
    rm = post.get("rank_math") or {}
    if rm:
        return rm.get("title") or "", rm.get("description") or ""

    return "", ""


# ---------------------------------------------------------------------------
# Main normalizer
# ---------------------------------------------------------------------------

def normalize_post(post: dict) -> dict:
    """
    Convert a raw WordPress REST API post dict to the ATMC shared state article slice.

    Returns a flat dict suitable for scoring and CSV export.
    """
    post_id = post.get("id") or 0
    url = post.get("link") or ""
    slug = post.get("slug") or ""
    status = post.get("status") or ""

    # Title — rendered field inside title object
    title_obj = post.get("title") or {}
    title = _strip_html(title_obj.get("rendered") or "")

    # Dates — prefer *_gmt for consistency; fall back to local
    published_at = post.get("date_gmt") or post.get("date") or ""
    modified_at = post.get("modified_gmt") or post.get("modified") or ""

    # Content — rendered HTML + plain text
    content_obj = post.get("content") or {}
    content_html = content_obj.get("rendered") or ""
    content_text = _strip_html(content_html)
    word_count = _word_count(content_text)

    # Excerpt
    excerpt_obj = post.get("excerpt") or {}
    excerpt_html = excerpt_obj.get("rendered") or ""
    excerpt = _strip_html(excerpt_html)

    # SEO meta
    meta_title, meta_description = _extract_seo_meta(post)

    # Author — ID only at this stage (Phase 1 does not resolve author names)
    author_id = post.get("author") or None

    # Taxonomy IDs
    categories = post.get("categories") or []
    tags = post.get("tags") or []

    return {
        # Core identifiers
        "post_id": post_id,
        "url": url,
        "slug": slug,
        "status": status,

        # Titles and meta
        "title": title,
        "meta_title": meta_title,
        "meta_description": meta_description,
        "excerpt": excerpt,

        # Dates (ISO-8601 strings)
        "published_at": published_at,
        "modified_at": modified_at,

        # Content
        "content_html": content_html,
        "content_text": content_text,
        "word_count": word_count,

        # Taxonomy
        "categories": categories,
        "tags": tags,
        "author_id": author_id,
    }
