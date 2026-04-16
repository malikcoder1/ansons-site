"""
Social Media Lead Scraper Agent
================================
Finds clothing brands, sportswear companies, and sports clubs across
Instagram, Facebook, and LinkedIn, then exports their contact info to CSV.

Usage:
    python -m agent.main                     # run with defaults
    python -m agent.main --platforms ig fb   # Instagram + Facebook only
    python -m agent.main --keywords "yoga wear" "football club"
    python -m agent.main --max 50 --headless false
    python -m agent.main --output leads/my_run.csv
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

from agent.scrapers.instagram import InstagramScraper
from agent.scrapers.facebook import FacebookScraper
from agent.scrapers.linkedin import LinkedInScraper
from agent.storage.csv_export import export_to_csv
from agent.utils.helpers import deduplicate_leads

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(name)s — %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("agent_run.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("agent")

# ---------------------------------------------------------------------------
# Default search keywords (clothing brands + sportswear + sports clubs)
# ---------------------------------------------------------------------------

DEFAULT_KEYWORDS: list[str] = [
    # Clothing / fashion brands
    "clothing brand",
    "fashion brand",
    "streetwear brand",
    "apparel company",
    # Sportswear
    "sportswear brand",
    "activewear brand",
    "athletic wear",
    "gym wear brand",
    "running gear brand",
    # Sports clubs
    "football club",
    "basketball club",
    "rugby club",
    "tennis club",
    "cycling club",
    "triathlon club",
]

PLATFORM_MAP = {
    "ig": ("Instagram", InstagramScraper),
    "instagram": ("Instagram", InstagramScraper),
    "fb": ("Facebook", FacebookScraper),
    "facebook": ("Facebook", FacebookScraper),
    "li": ("LinkedIn", LinkedInScraper),
    "linkedin": ("LinkedIn", LinkedInScraper),
}


# ---------------------------------------------------------------------------
# Core run function
# ---------------------------------------------------------------------------

def run(
    platforms: list[str],
    keywords: list[str],
    max_results: int,
    headless: bool,
    proxy: str | None,
    output_dir: str,
    output_file: str | None,
) -> str:
    """
    Execute the scraping pipeline and return the path to the CSV file.
    """
    all_leads: list[dict] = []

    for platform_key in platforms:
        platform_key = platform_key.lower()
        if platform_key not in PLATFORM_MAP:
            logger.warning("Unknown platform '%s' — skipping.", platform_key)
            continue

        platform_label, ScraperClass = PLATFORM_MAP[platform_key]
        logger.info("=" * 60)
        logger.info("Starting %s scraper  (max=%d)", platform_label, max_results)
        logger.info("=" * 60)

        try:
            with ScraperClass(headless=headless, proxy=proxy) as scraper:
                leads = scraper.search(keywords=keywords, max_results=max_results)
                all_leads.extend(leads)
                logger.info(
                    "%s: collected %d leads", platform_label, len(leads)
                )
        except Exception as exc:
            logger.error("Scraper failed for %s: %s", platform_label, exc, exc_info=True)

    # Deduplicate
    unique_leads = deduplicate_leads(all_leads)
    logger.info(
        "Total unique leads: %d (from %d raw)", len(unique_leads), len(all_leads)
    )

    # Export
    if not unique_leads:
        logger.warning("No leads collected — CSV not written.")
        return ""

    csv_path = export_to_csv(
        unique_leads,
        output_dir=output_dir,
        filename=output_file,
    )
    logger.info("Results saved to: %s", csv_path)
    return csv_path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Social Media Lead Scraper — clothing brands & sports clubs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--platforms",
        nargs="+",
        default=["ig", "fb", "li"],
        metavar="PLATFORM",
        help="Platforms to scrape: ig, fb, li  (default: all three)",
    )
    parser.add_argument(
        "--keywords",
        nargs="+",
        default=None,
        metavar="KEYWORD",
        help="Search keywords (default: built-in clothing/sports list)",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=30,
        dest="max_results",
        help="Max leads per platform (default: 30)",
    )
    parser.add_argument(
        "--headless",
        type=lambda v: v.lower() != "false",
        default=True,
        metavar="true|false",
        help="Run browser headless (default: true)",
    )
    parser.add_argument(
        "--proxy",
        default=None,
        metavar="http://host:port",
        help="Optional proxy URL",
    )
    parser.add_argument(
        "--output-dir",
        default="leads",
        metavar="DIR",
        help="Directory for CSV output (default: leads/)",
    )
    parser.add_argument(
        "--output",
        default=None,
        dest="output_file",
        metavar="FILENAME",
        help="Override output filename (default: auto-timestamped)",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    keywords = args.keywords or DEFAULT_KEYWORDS

    logger.info("Lead Scraper Agent starting")
    logger.info("Platforms : %s", args.platforms)
    logger.info("Keywords  : %s", keywords[:5], )  # show first 5
    logger.info("Max/platform: %d", args.max_results)
    logger.info("Headless  : %s", args.headless)

    csv_path = run(
        platforms=args.platforms,
        keywords=keywords,
        max_results=args.max_results,
        headless=args.headless,
        proxy=args.proxy,
        output_dir=args.output_dir,
        output_file=args.output_file,
    )

    if csv_path:
        print(f"\nDone! Leads saved to: {csv_path}")
    else:
        print("\nNo leads were collected. Check agent_run.log for details.")
        sys.exit(1)


if __name__ == "__main__":
    main()
