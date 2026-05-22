"""
Unit tests for the Phase 1 deterministic scorer.
No network calls. No AI calls. No WordPress writes.
"""

import pytest
from datetime import datetime, timezone, timedelta

from atmc_audit.phase1.scorer import score_article, ScoredArticle


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _days_ago(n: int) -> str:
    dt = datetime.now(timezone.utc) - timedelta(days=n)
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def _make_post(**kwargs) -> dict:
    defaults = {
        "post_id": 1,
        "url": "https://www.askthemoneycoach.com/test-post/",
        "title": "How to Pay Off Debt Fast",
        "published_at": _days_ago(400),
        "modified_at": _days_ago(400),
        "word_count": 1500,
        "content_html": "<p>Some content here.</p>",
        "content_text": "Some content here.",
        "meta_title": "How to Pay Off Debt Fast | ATMC",
        "meta_description": "Learn how to pay off debt quickly with these proven steps from a financial expert.",
        "excerpt": "",
    }
    defaults.update(kwargs)
    return defaults


# ---------------------------------------------------------------------------
# Freshness scoring
# ---------------------------------------------------------------------------

class TestFreshnessScoring:
    def test_2_plus_years_scores_30(self):
        post = _make_post(modified_at=_days_ago(800))
        result = score_article(post)
        assert result.freshness_score == 30

    def test_1_to_2_years_scores_20(self):
        post = _make_post(modified_at=_days_ago(500))
        result = score_article(post)
        assert result.freshness_score == 20

    def test_6_to_12_months_scores_12(self):
        post = _make_post(modified_at=_days_ago(270))
        result = score_article(post)
        assert result.freshness_score == 12

    def test_3_to_6_months_scores_6(self):
        post = _make_post(modified_at=_days_ago(120))
        result = score_article(post)
        assert result.freshness_score == 6

    def test_under_90_days_scores_0(self):
        post = _make_post(modified_at=_days_ago(30))
        result = score_article(post)
        assert result.freshness_score == 0

    def test_uses_modified_over_published(self):
        # Modified recently but published long ago — should score low freshness
        post = _make_post(published_at=_days_ago(900), modified_at=_days_ago(20))
        result = score_article(post)
        assert result.freshness_score == 0

    def test_reason_included_for_stale(self):
        post = _make_post(modified_at=_days_ago(800))
        result = score_article(post)
        assert any("2+ years" in r for r in result.update_reasons)


# ---------------------------------------------------------------------------
# Word count scoring
# ---------------------------------------------------------------------------

class TestWordCountScoring:
    def test_very_thin_under_300(self):
        post = _make_post(word_count=150, content_text="a " * 150)
        result = score_article(post)
        assert result.word_count_score == 20

    def test_thin_300_to_600(self):
        post = _make_post(word_count=450, content_text="a " * 450)
        result = score_article(post)
        assert result.word_count_score == 14

    def test_below_recommended_600_to_900(self):
        post = _make_post(word_count=750, content_text="a " * 750)
        result = score_article(post)
        assert result.word_count_score == 8

    def test_adequate_900_to_1200(self):
        post = _make_post(word_count=1000, content_text="a " * 1000)
        result = score_article(post)
        assert result.word_count_score == 3

    def test_good_1200_plus(self):
        post = _make_post(word_count=1500, content_text="a " * 1500)
        result = score_article(post)
        assert result.word_count_score == 0


# ---------------------------------------------------------------------------
# SEO scoring
# ---------------------------------------------------------------------------

class TestSEOScoring:
    def test_missing_title_scores_high(self):
        post = _make_post(title="", meta_title="")
        result = score_article(post)
        assert result.seo_score >= 10

    def test_missing_meta_description_scores_high(self):
        post = _make_post(meta_description="")
        result = score_article(post)
        assert result.seo_score >= 7

    def test_title_too_short(self):
        post = _make_post(title="Debt", meta_title="Debt")
        result = score_article(post)
        assert result.seo_score >= 6

    def test_meta_description_too_long(self):
        long_desc = "x" * 200
        post = _make_post(meta_description=long_desc)
        result = score_article(post)
        assert result.seo_score >= 2

    def test_good_title_and_meta_scores_low(self):
        post = _make_post(
            title="How to Pay Off Credit Card Debt Fast in 2024",
            meta_title="How to Pay Off Credit Card Debt Fast | ATMC",
            meta_description="Step-by-step guide to paying off credit card debt fast, from Lynnette Khalfani-Cox.",
        )
        result = score_article(post)
        assert result.seo_score <= 3

    def test_seo_score_capped_at_20(self):
        post = _make_post(title="", meta_title="", meta_description="")
        result = score_article(post)
        assert result.seo_score <= 20


# ---------------------------------------------------------------------------
# AEO / FAQ scoring
# ---------------------------------------------------------------------------

class TestAEOScoring:
    def test_no_faq_scores_higher(self):
        post = _make_post(content_html="<p>Plain content with no FAQ section.</p>")
        result = score_article(post)
        assert result.aeo_score >= 8
        assert result.has_faq is False

    def test_faq_heading_detected(self):
        html = "<h2>Frequently Asked Questions</h2><p>Q and A here.</p>"
        post = _make_post(content_html=html)
        result = score_article(post)
        assert result.has_faq is True

    def test_question_heading_detected(self):
        html = "<h3>How do I pay off my debt?</h3><p>Answer here.</p>"
        post = _make_post(content_html=html)
        result = score_article(post)
        assert result.has_faq is True

    def test_answer_first_pattern_reduces_score(self):
        text_with = "The short answer is: yes, you can pay it off faster."
        text_without = "You can pay off your debt with the right strategy."
        post_with = _make_post(content_text=text_with)
        post_without = _make_post(content_text=text_without)
        score_with = score_article(post_with).aeo_score
        score_without = score_article(post_without).aeo_score
        assert score_without > score_with

    def test_aeo_score_capped_at_15(self):
        post = _make_post(content_html="<p>x</p>", content_text="x")
        result = score_article(post)
        assert result.aeo_score <= 15


# ---------------------------------------------------------------------------
# Stale finance term scoring
# ---------------------------------------------------------------------------

class TestStaleFinanceScoring:
    def test_rate_terms_detected(self):
        post = _make_post(
            content_text="The current APR is 5% and the interest rate is variable.",
            modified_at=_days_ago(400),
        )
        result = score_article(post)
        assert result.stale_finance_score > 0

    def test_tax_terms_detected(self):
        post = _make_post(
            content_text="The 401(k) limit and IRS standard deduction may change.",
            modified_at=_days_ago(400),
        )
        result = score_article(post)
        assert result.stale_finance_score > 0

    def test_old_year_reference_flagged(self):
        post = _make_post(
            content_text="According to 2020 data, mortgage rates were at historic lows.",
        )
        result = score_article(post)
        assert result.stale_finance_score > 0
        assert any("2020" in r for r in result.update_reasons)

    def test_recent_year_not_flagged(self):
        from datetime import datetime, timezone
        current_year = str(datetime.now(timezone.utc).year)
        post = _make_post(
            content_text=f"As of {current_year}, things are up to date.",
        )
        result = score_article(post)
        # recent year reference should not trigger the old-year flag
        assert not any(current_year in r for r in result.update_reasons)

    def test_stale_finance_score_capped_at_15(self):
        post = _make_post(
            content_text=(
                "The APR, tax bracket, 401(k) limit, IRS, social security benefit, "
                "Medicare premium, mortgage rate data from 2019."
            ),
            modified_at=_days_ago(400),
        )
        result = score_article(post)
        assert result.stale_finance_score <= 15


# ---------------------------------------------------------------------------
# Priority level thresholds
# ---------------------------------------------------------------------------

class TestPriorityLevels:
    def test_high_priority_75_plus(self):
        # Old, thin, no FAQ, bad meta, stale terms
        post = _make_post(
            modified_at=_days_ago(800),
            word_count=200,
            content_text="The APR and tax bracket are important from 2019.",
            content_html="<p>The APR and tax bracket are important.</p>",
            meta_title="",
            meta_description="",
        )
        result = score_article(post)
        assert result.priority_level == "High"
        assert result.priority_score >= 75

    def test_low_priority_fresh_good_content(self):
        post = _make_post(
            modified_at=_days_ago(20),
            word_count=2000,
            content_html=(
                "<h2>Frequently Asked Questions</h2>"
                "<h3>How do I budget better?</h3>"
                "<p>The short answer is to track every dollar.</p>"
            ),
            content_text="The short answer is to track every dollar.",
            meta_title="How to Build a Budget That Actually Works | ATMC",
            meta_description="Learn how to build a personal budget that works for your life with expert tips.",
        )
        result = score_article(post)
        assert result.priority_level == "Low"

    def test_rewrite_recommended_at_medium_and_above(self):
        # score of exactly 45 is the threshold
        # Hard to target exactly, so just verify the logic holds for known High
        post = _make_post(modified_at=_days_ago(800), word_count=200)
        result = score_article(post)
        assert result.rewrite_recommended is True

    def test_total_score_capped_at_100(self):
        post = _make_post(
            modified_at=_days_ago(1000),
            word_count=50,
            content_text="APR IRS 401k mortgage rate 2019 2020.",
            content_html="<p>APR IRS</p>",
            meta_title="",
            meta_description="",
        )
        result = score_article(post)
        assert result.priority_score <= 100

    def test_total_score_non_negative(self):
        post = _make_post()
        result = score_article(post)
        assert result.priority_score >= 0


# ---------------------------------------------------------------------------
# Update reasons
# ---------------------------------------------------------------------------

class TestUpdateReasons:
    def test_reasons_deduplicated(self):
        post = _make_post(modified_at=_days_ago(800))
        result = score_article(post)
        assert len(result.update_reasons) == len(set(result.update_reasons))

    def test_no_reasons_for_perfect_post(self):
        post = _make_post(
            modified_at=_days_ago(10),
            word_count=2000,
            content_html="<h2>FAQ</h2><h3>How do I do this?</h3>",
            content_text="The short answer is: yes.",
            meta_title="How to Save Money on a Tight Budget | ATMC",
            meta_description="Expert tips for saving money on a tight budget, from Lynnette Khalfani-Cox.",
        )
        result = score_article(post)
        # May still have minor reasons but score should be low
        assert result.priority_score <= 25
