"""
Exports scored articles to CSV.

Column order matches the Phase 1 spec exactly:
  URL, Title, Post ID, Published Date, Modified Date, Word Count,
  Has FAQ, Priority Score, Priority Level, Update Reasons, Rewrite Recommended

Also writes a detailed sub-scores CSV for debugging/calibration.
"""

from __future__ import annotations

import csv
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from .scorer import ScoredArticle

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Main export
# ---------------------------------------------------------------------------

_MAIN_FIELDS = [
    "URL",
    "Title",
    "Post ID",
    "Published Date",
    "Modified Date",
    "Word Count",
    "Has FAQ",
    "Priority Score",
    "Priority Level",
    "Update Reasons",
    "Rewrite Recommended",
]

_DETAIL_FIELDS = _MAIN_FIELDS + [
    "Freshness Score",
    "Word Count Score",
    "SEO Score",
    "AEO Score",
    "Stale Finance Score",
]


def export_to_csv(
    articles: list[ScoredArticle],
    output_dir: str = "./output",
) -> tuple[str, str]:
    """
    Write two CSV files to output_dir:
      - atmc_audit_<timestamp>.csv        (main spec columns)
      - atmc_audit_detail_<timestamp>.csv (includes sub-scores)

    Returns (main_path, detail_path).
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    main_path = os.path.join(output_dir, f"atmc_audit_{ts}.csv")
    detail_path = os.path.join(output_dir, f"atmc_audit_detail_{ts}.csv")

    _write_csv(main_path, articles, _MAIN_FIELDS, include_detail=False)
    _write_csv(detail_path, articles, _DETAIL_FIELDS, include_detail=True)

    logger.info("Audit CSV written: %s", main_path)
    logger.info("Detail CSV written: %s", detail_path)
    return main_path, detail_path


def _write_csv(path: str, articles: list[ScoredArticle], fields: list[str], *, include_detail: bool) -> None:
    # Sort: High first, then Medium, then Low; within level sort by score desc.
    level_order = {"High": 0, "Medium": 1, "Low": 2}
    sorted_articles = sorted(
        articles,
        key=lambda a: (level_order.get(a.priority_level, 9), -a.priority_score),
    )

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for a in sorted_articles:
            row = _to_row(a, include_detail=include_detail)
            writer.writerow(row)


def _to_row(a: ScoredArticle, *, include_detail: bool) -> dict:
    row = {
        "URL": a.url,
        "Title": a.title,
        "Post ID": a.post_id,
        "Published Date": a.published_at,
        "Modified Date": a.modified_at,
        "Word Count": a.word_count,
        "Has FAQ": "Yes" if a.has_faq else "No",
        "Priority Score": a.priority_score,
        "Priority Level": a.priority_level,
        "Update Reasons": " | ".join(a.update_reasons),
        "Rewrite Recommended": "Yes" if a.rewrite_recommended else "No",
    }
    if include_detail:
        row.update({
            "Freshness Score": a.freshness_score,
            "Word Count Score": a.word_count_score,
            "SEO Score": a.seo_score,
            "AEO Score": a.aeo_score,
            "Stale Finance Score": a.stale_finance_score,
        })
    return row
