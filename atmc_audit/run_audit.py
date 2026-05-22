#!/usr/bin/env python3
"""
ATMC Editorial Brain v1 — Phase 1: Read-Only Content Audit

Usage:
    python -m atmc_audit.run_audit [--max-posts N] [--output-dir PATH]

Reads credentials from .env file in the project root.
Writes two CSV files to the output directory:
  - atmc_audit_<timestamp>.csv         (main audit columns)
  - atmc_audit_detail_<timestamp>.csv  (includes sub-scores for calibration)

This script is strictly READ-ONLY:
  - No WordPress writes
  - No drafts created
  - No posts modified
  - No AI/LLM calls
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the project root (two levels up from this file).
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_PROJECT_ROOT / ".env")

from atmc_audit.phase1.exporter import export_to_csv
from atmc_audit.phase1.normalizer import normalize_post
from atmc_audit.phase1.scorer import score_article
from atmc_audit.phase1.wp_client import (
    AuthenticationError,
    WordPressAPIError,
    WordPressReadOnlyClient,
)


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )


def _require_env(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if not val:
        print(f"ERROR: Required environment variable {key} is not set.", file=sys.stderr)
        print("  Copy .env.example to .env and fill in your credentials.", file=sys.stderr)
        sys.exit(1)
    return val


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ATMC Editorial Brain v1 — Phase 1 Read-Only Audit",
    )
    parser.add_argument(
        "--max-posts",
        type=int,
        default=None,
        metavar="N",
        help="Limit number of posts fetched (useful for testing)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=os.environ.get("OUTPUT_DIR", "./output"),
        metavar="PATH",
        help="Directory to write CSV output (default: ./output)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging",
    )
    args = parser.parse_args(argv)

    _configure_logging(args.verbose)
    logger = logging.getLogger("atmc_audit")

    # ---- Credentials -------------------------------------------------------
    site_url = _require_env("WP_SITE_URL")
    username = _require_env("WP_USERNAME")
    app_password = _require_env("WP_APP_PASSWORD")

    # WP_MAX_POSTS env var as fallback if --max-posts not passed
    max_posts = args.max_posts
    if max_posts is None:
        env_max = os.environ.get("WP_MAX_POSTS", "").strip()
        if env_max.isdigit():
            max_posts = int(env_max)

    logger.info("=" * 60)
    logger.info("ATMC Editorial Brain v1 — Phase 1 Audit")
    logger.info("Site: %s", site_url)
    logger.info("Max posts: %s", max_posts or "all")
    logger.info("Output dir: %s", args.output_dir)
    logger.info("=" * 60)

    # ---- Fetch -------------------------------------------------------------
    client = WordPressReadOnlyClient(site_url, username, app_password)

    scored: list = []
    errors: list[str] = []
    fetch_count = 0

    try:
        for raw_post in client.iter_published_posts(max_posts=max_posts):
            fetch_count += 1
            post_id = raw_post.get("id", "?")
            try:
                normalized = normalize_post(raw_post)
                result = score_article(normalized)
                scored.append(result)
                logger.debug(
                    "Post %s | score=%d (%s) | %s",
                    post_id,
                    result.priority_score,
                    result.priority_level,
                    result.url,
                )
            except Exception as exc:
                msg = f"Post {post_id}: normalization/scoring error — {exc}"
                logger.warning(msg)
                errors.append(msg)

    except AuthenticationError as exc:
        logger.error("Authentication failed: %s", exc)
        return 1
    except WordPressAPIError as exc:
        logger.error("WordPress API error: %s", exc)
        return 1

    if not scored:
        logger.error("No articles scored. Check credentials and site URL.")
        return 1

    # ---- Summary -----------------------------------------------------------
    high = sum(1 for a in scored if a.priority_level == "High")
    medium = sum(1 for a in scored if a.priority_level == "Medium")
    low = sum(1 for a in scored if a.priority_level == "Low")

    logger.info("-" * 60)
    logger.info("Articles fetched : %d", fetch_count)
    logger.info("Articles scored  : %d", len(scored))
    logger.info("High priority    : %d", high)
    logger.info("Medium priority  : %d", medium)
    logger.info("Low priority     : %d", low)
    logger.info("Rewrite suggested: %d", sum(1 for a in scored if a.rewrite_recommended))
    if errors:
        logger.warning("Errors           : %d (see detail log)", len(errors))
    logger.info("-" * 60)

    # ---- Export ------------------------------------------------------------
    main_path, detail_path = export_to_csv(scored, output_dir=args.output_dir)

    print()
    print("Audit complete.")
    print(f"  Main CSV   : {main_path}")
    print(f"  Detail CSV : {detail_path}")
    print()
    print(f"  {high} High priority  |  {medium} Medium  |  {low} Low")

    return 0


if __name__ == "__main__":
    sys.exit(main())
