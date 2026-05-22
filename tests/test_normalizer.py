"""
Unit tests for the Phase 1 normalizer.
Uses synthetic WordPress REST API post shapes — no network calls.
"""

import pytest
from atmc_audit.phase1.normalizer import normalize_post


def _make_wp_post(**kwargs) -> dict:
    base = {
        "id": 42,
        "link": "https://www.askthemoneycoach.com/sample-post/",
        "slug": "sample-post",
        "status": "publish",
        "date_gmt": "2022-06-15T10:00:00",
        "modified_gmt": "2023-01-20T14:30:00",
        "title": {"rendered": "Sample Post Title"},
        "excerpt": {"rendered": "<p>This is the excerpt.</p>\n"},
        "content": {
            "rendered": "<p>This is the body content. It has multiple words.</p>"
        },
        "categories": [3, 7],
        "tags": [12],
        "author": 1,
    }
    base.update(kwargs)
    return base


class TestCoreFieldExtraction:
    def test_post_id_extracted(self):
        result = normalize_post(_make_wp_post())
        assert result["post_id"] == 42

    def test_url_extracted(self):
        result = normalize_post(_make_wp_post())
        assert result["url"] == "https://www.askthemoneycoach.com/sample-post/"

    def test_slug_extracted(self):
        result = normalize_post(_make_wp_post())
        assert result["slug"] == "sample-post"

    def test_title_stripped_of_html(self):
        wp = _make_wp_post(title={"rendered": "<b>My Title</b>"})
        result = normalize_post(wp)
        assert result["title"] == "My Title"
        assert "<b>" not in result["title"]

    def test_dates_use_gmt(self):
        result = normalize_post(_make_wp_post())
        assert result["published_at"] == "2022-06-15T10:00:00"
        assert result["modified_at"] == "2023-01-20T14:30:00"

    def test_dates_fallback_to_local(self):
        wp = _make_wp_post()
        del wp["date_gmt"]
        del wp["modified_gmt"]
        wp["date"] = "2022-06-15T10:00:00"
        wp["modified"] = "2023-01-20T14:30:00"
        result = normalize_post(wp)
        assert result["published_at"] == "2022-06-15T10:00:00"
        assert result["modified_at"] == "2023-01-20T14:30:00"

    def test_categories_extracted(self):
        result = normalize_post(_make_wp_post())
        assert result["categories"] == [3, 7]

    def test_tags_extracted(self):
        result = normalize_post(_make_wp_post())
        assert result["tags"] == [12]


class TestContentExtraction:
    def test_html_stripped_from_content(self):
        wp = _make_wp_post(content={"rendered": "<p>Hello <strong>world</strong>.</p>"})
        result = normalize_post(wp)
        assert "<p>" not in result["content_text"]
        assert "Hello world" in result["content_text"]

    def test_word_count_computed(self):
        wp = _make_wp_post(content={"rendered": "<p>One two three four five.</p>"})
        result = normalize_post(wp)
        assert result["word_count"] == 5

    def test_empty_content_gives_zero_word_count(self):
        wp = _make_wp_post(content={"rendered": ""})
        result = normalize_post(wp)
        assert result["word_count"] == 0

    def test_excerpt_stripped(self):
        result = normalize_post(_make_wp_post())
        assert "<p>" not in result["excerpt"]
        assert "excerpt" in result["excerpt"]


class TestSEOMetaExtraction:
    def test_yoast_title_extracted(self):
        wp = _make_wp_post(
            yoast_head_json={
                "title": "Yoast SEO Title | ATMC",
                "description": "A nice meta description from Yoast.",
            }
        )
        result = normalize_post(wp)
        assert result["meta_title"] == "Yoast SEO Title | ATMC"
        assert result["meta_description"] == "A nice meta description from Yoast."

    def test_rank_math_meta_extracted(self):
        wp = _make_wp_post(
            meta={
                "rank_math_title": "Rank Math Title | ATMC",
                "rank_math_description": "Rank Math description text.",
            }
        )
        result = normalize_post(wp)
        assert result["meta_title"] == "Rank Math Title | ATMC"
        assert result["meta_description"] == "Rank Math description text."

    def test_no_seo_plugin_returns_empty_strings(self):
        wp = _make_wp_post()
        result = normalize_post(wp)
        assert result["meta_title"] == ""
        assert result["meta_description"] == ""

    def test_yoast_preferred_over_rank_math(self):
        wp = _make_wp_post(
            yoast_head_json={"title": "Yoast Title", "description": "Yoast desc"},
            meta={"rank_math_title": "RM Title", "rank_math_description": "RM desc"},
        )
        result = normalize_post(wp)
        assert result["meta_title"] == "Yoast Title"


class TestEdgeCases:
    def test_missing_fields_dont_raise(self):
        result = normalize_post({})
        assert result["post_id"] == 0
        assert result["title"] == ""
        assert result["word_count"] == 0

    def test_html_entities_decoded(self):
        wp = _make_wp_post(title={"rendered": "How to Save Money &amp; Pay Off Debt"})
        result = normalize_post(wp)
        assert "&amp;" not in result["title"]
        assert "&" in result["title"]
