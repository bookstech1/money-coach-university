"""
Deterministic article scorer for ATMC Editorial Brain v1 — Phase 1.

No LLM calls. No network calls. Pure logic applied to normalized post data.

Scoring weights (sum to 100):
  Freshness Risk    30
  Word Count Risk   20
  SEO Weakness      20
  AEO / FAQ Gap     15
  Stale Finance     15
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

# ---------------------------------------------------------------------------
# Stale finance term lists
# ---------------------------------------------------------------------------

# Terms that signal time-sensitive financial data likely to go stale.
# Matched case-insensitively against the full article text.
RATE_TERMS = [
    "interest rate", "apr", "apy", "mortgage rate", "prime rate",
    "fed rate", "federal funds rate", "yield", "savings rate",
    "cd rate", "high-yield savings",
]

TAX_TERMS = [
    "tax bracket", "standard deduction", "irs", "401(k) limit",
    "ira contribution", "roth ira", "roth 401", "gift tax",
    "estate tax", "capital gains tax", "medicare surtax",
    "social security tax", "fica",
]

BENEFIT_TERMS = [
    "social security benefit", "cola", "cost-of-living adjustment",
    "medicare premium", "medicaid", "snap benefit", "poverty line",
    "federal poverty level", "minimum wage",
]

STAT_PATTERN = re.compile(
    r"""
    (?:
        \d{1,3}(?:,\d{3})*(?:\.\d+)?   # numeric value
        \s*%                             # percentage
    )
    |
    (?:
        \$\s*\d{1,3}(?:,\d{3})*         # dollar amount
    )
    """,
    re.VERBOSE,
)

# Year references older than this trigger the stale-stat flag.
# We flag years mentioned in the text that are ≥ 2 years before today.
YEAR_PATTERN = re.compile(r"\b(20\d{2})\b")

# ---------------------------------------------------------------------------
# FAQ detection
# ---------------------------------------------------------------------------

# WordPress stores HTML, not Markdown, so only check HTML heading tags.
# re.VERBOSE is intentionally NOT used here to avoid '#' being parsed as a comment.
FAQ_HEADING_PATTERN = re.compile(
    r"(?i)<h[23][^>]*>[^<]*(?:faq|frequently\s+asked|common\s+question)[^<]*</h[23]>",
    re.DOTALL,
)

QUESTION_HEADING_PATTERN = re.compile(
    r"""
    (?i)<h[23][^>]*>[^<]*\?[^<]*</h[23]>
    """,
    re.VERBOSE,
)


# ---------------------------------------------------------------------------
# Title / meta weakness
# ---------------------------------------------------------------------------

WEAK_TITLE_SIGNALS = [
    re.compile(r"^\s*(?:home|page|post|article|untitled)\s*$", re.IGNORECASE),
    re.compile(r"^\s*\d+\s*$"),   # numeric-only title
]

# Finance-specific power words that indicate a meaningful title
STRONG_TITLE_TERMS = [
    "how", "why", "what", "best", "top", "guide", "tips", "steps",
    "ways", "should", "can", "avoid", "fix", "mistakes", "complete",
    "ultimate", "save", "pay", "debt", "money", "budget", "credit",
    "loan", "invest", "retire",
]


@dataclass
class ScoredArticle:
    post_id: int
    url: str
    title: str
    published_at: str
    modified_at: str
    word_count: int
    has_faq: bool
    priority_score: int
    priority_level: str
    update_reasons: list[str] = field(default_factory=list)
    rewrite_recommended: bool = False

    # Sub-scores for transparency
    freshness_score: int = 0
    word_count_score: int = 0
    seo_score: int = 0
    aeo_score: int = 0
    stale_finance_score: int = 0


# ---------------------------------------------------------------------------
# Main scorer
# ---------------------------------------------------------------------------

def score_article(post: dict) -> ScoredArticle:
    """
    Score one normalized post dict. Returns a ScoredArticle.

    post dict keys expected (all optional except post_id/url/title):
      post_id, url, title, published_at, modified_at,
      content_text, content_html, excerpt, meta_title, meta_description
    """
    now = datetime.now(timezone.utc)
    reasons: list[str] = []

    # ---- 1. Freshness Risk (0-30) ----------------------------------------
    freshness_score = 0
    published_at_str = post.get("published_at") or ""
    modified_at_str = post.get("modified_at") or ""

    pub_dt = _parse_dt(published_at_str)
    mod_dt = _parse_dt(modified_at_str)

    # Use the more recent of published/modified as the effective age baseline.
    effective_dt = mod_dt or pub_dt
    age_days = (now - effective_dt).days if effective_dt else 9999

    if age_days >= 730:       # 2+ years
        freshness_score = 30
        reasons.append(f"Last updated {age_days} days ago (2+ years)")
    elif age_days >= 365:     # 1-2 years
        freshness_score = 20
        reasons.append(f"Last updated {age_days} days ago (1-2 years)")
    elif age_days >= 180:     # 6-12 months
        freshness_score = 12
        reasons.append(f"Last updated {age_days} days ago (6-12 months)")
    elif age_days >= 90:      # 3-6 months
        freshness_score = 6
        reasons.append(f"Last updated {age_days} days ago (3-6 months)")
    # < 90 days: 0

    # ---- 2. Word Count Risk (0-20) ----------------------------------------
    word_count = post.get("word_count") or 0
    word_count_score = 0

    if word_count < 300:
        word_count_score = 20
        reasons.append(f"Very thin content ({word_count} words)")
    elif word_count < 600:
        word_count_score = 14
        reasons.append(f"Thin content ({word_count} words)")
    elif word_count < 900:
        word_count_score = 8
        reasons.append(f"Below recommended length ({word_count} words)")
    elif word_count < 1200:
        word_count_score = 3
    # 1200+ words: 0

    # ---- 3. SEO Weakness (0-20) -------------------------------------------
    seo_score = 0
    title = post.get("title") or ""
    meta_title = post.get("meta_title") or ""
    meta_description = post.get("meta_description") or ""

    display_title = meta_title or title

    # Weak or missing title
    title_is_weak = False
    if not display_title.strip():
        seo_score += 10
        title_is_weak = True
        reasons.append("Missing title")
    elif len(display_title) < 20:
        seo_score += 6
        title_is_weak = True
        reasons.append(f"Title too short ({len(display_title)} chars)")
    elif len(display_title) > 70:
        seo_score += 3
        reasons.append(f"Title too long ({len(display_title)} chars, >70)")
    elif not any(t in display_title.lower() for t in STRONG_TITLE_TERMS):
        seo_score += 4
        title_is_weak = True
        reasons.append("Title lacks focus keyword signals")

    for pattern in WEAK_TITLE_SIGNALS:
        if pattern.match(display_title):
            seo_score = max(seo_score, 8)
            title_is_weak = True
            reasons.append("Title appears generic or placeholder")
            break

    # Missing or weak meta description
    if not meta_description.strip():
        seo_score += 7
        reasons.append("Missing meta description")
    elif len(meta_description) < 50:
        seo_score += 4
        reasons.append(f"Meta description too short ({len(meta_description)} chars)")
    elif len(meta_description) > 160:
        seo_score += 2
        reasons.append(f"Meta description too long ({len(meta_description)} chars, >160)")

    seo_score = min(seo_score, 20)

    # ---- 4. AEO / FAQ Gap (0-15) -----------------------------------------
    aeo_score = 0
    content_html = post.get("content_html") or ""
    content_text = post.get("content_text") or ""

    has_faq_section = bool(FAQ_HEADING_PATTERN.search(content_html))
    has_question_headings = bool(QUESTION_HEADING_PATTERN.search(content_html))
    has_faq = has_faq_section or has_question_headings

    if not has_faq_section:
        aeo_score += 8
        reasons.append("No FAQ section detected")

    if not has_question_headings:
        aeo_score += 4
        reasons.append("No question-based subheadings detected")

    # Check for answer-first patterns: "The short answer is", "In short:", etc.
    answer_first_pattern = re.compile(
        r"(?i)(the short answer|in short|in brief|bottom line|key takeaway|tldr|tl;dr)",
    )
    if not answer_first_pattern.search(content_text):
        aeo_score += 3
        reasons.append("No answer-first summary detected")

    aeo_score = min(aeo_score, 15)

    # ---- 5. Stale Finance Terms (0-15) ------------------------------------
    stale_finance_score = 0
    combined_text = (content_text or "").lower()

    has_rate_terms = any(t in combined_text for t in RATE_TERMS)
    has_tax_terms = any(t in combined_text for t in TAX_TERMS)
    has_benefit_terms = any(t in combined_text for t in BENEFIT_TERMS)

    stale_term_hits: list[str] = []
    if has_rate_terms:
        stale_term_hits.append("interest rate / APR terms")
    if has_tax_terms:
        stale_term_hits.append("tax / IRS terms")
    if has_benefit_terms:
        stale_term_hits.append("benefit / threshold terms")

    if stale_term_hits:
        # More stale term categories = higher risk, especially if article is old
        base = 5 * len(stale_term_hits)
        # Double the weight if the content is also stale by age
        if age_days >= 180:
            base = int(base * 1.5)
        stale_finance_score = min(base, 15)
        reasons.append(f"Contains time-sensitive finance terms: {', '.join(stale_term_hits)}")

    # Check for specific year references that are 2+ years old
    year_matches = YEAR_PATTERN.findall(combined_text)
    old_years = [y for y in set(year_matches) if (now.year - int(y)) >= 2]
    if old_years:
        stale_finance_score = min(stale_finance_score + 5, 15)
        reasons.append(f"Contains year references that may be stale: {', '.join(sorted(old_years))}")

    # ---- Aggregate --------------------------------------------------------
    total = freshness_score + word_count_score + seo_score + aeo_score + stale_finance_score
    total = max(0, min(100, total))

    if total >= 75:
        level = "High"
    elif total >= 45:
        level = "Medium"
    else:
        level = "Low"

    rewrite_recommended = total >= 45

    # De-duplicate reasons while preserving order
    seen: set[str] = set()
    deduped: list[str] = []
    for r in reasons:
        if r not in seen:
            seen.add(r)
            deduped.append(r)

    return ScoredArticle(
        post_id=post.get("post_id", 0),
        url=post.get("url", ""),
        title=title,
        published_at=published_at_str,
        modified_at=modified_at_str,
        word_count=word_count,
        has_faq=has_faq,
        priority_score=total,
        priority_level=level,
        update_reasons=deduped,
        rewrite_recommended=rewrite_recommended,
        freshness_score=freshness_score,
        word_count_score=word_count_score,
        seo_score=seo_score,
        aeo_score=aeo_score,
        stale_finance_score=stale_finance_score,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_dt(s: str) -> Optional[datetime]:
    if not s:
        return None
    # WordPress REST API returns ISO-8601, e.g. "2021-03-15T14:22:00"
    # May or may not have timezone. Treat naive as UTC.
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None
