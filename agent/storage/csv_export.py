"""CSV export for collected leads."""
from __future__ import annotations

import csv
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Canonical column order in the output CSV
COLUMNS = [
    "platform",
    "full_name",
    "handle",
    "profile_url",
    "emails",
    "phones",
    "website",
    "category",
    "bio",
    "scraped_at",
]


def export_to_csv(
    leads: list[dict],
    output_dir: str = "leads",
    filename: Optional[str] = None,
) -> str:
    """
    Write leads to a CSV file.

    Args:
        leads: list of lead dicts (any subset of COLUMNS keys).
        output_dir: directory to save the file.
        filename: override the auto-generated filename.

    Returns:
        Absolute path to the written CSV file.
    """
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    if filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"leads_{timestamp}.csv"

    filepath = output_path / filename

    now = datetime.now().isoformat(timespec="seconds")

    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=COLUMNS,
            extrasaction="ignore",
            quoting=csv.QUOTE_ALL,
        )
        writer.writeheader()
        for lead in leads:
            row = {col: lead.get(col, "") for col in COLUMNS}
            row["scraped_at"] = now
            writer.writerow(row)

    logger.info("Exported %d leads to %s", len(leads), filepath.resolve())
    return str(filepath.resolve())


def merge_csv_files(input_paths: list[str], output_path: str) -> str:
    """Merge multiple CSV lead files into one, deduplicating by email."""
    seen_emails: set[str] = set()
    all_rows: list[dict] = []

    for path in input_paths:
        try:
            with open(path, newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    emails = row.get("emails", "").lower()
                    if emails and emails in seen_emails:
                        continue
                    seen_emails.add(emails)
                    all_rows.append(row)
        except Exception as exc:
            logger.warning("Could not read %s: %s", path, exc)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=COLUMNS, extrasaction="ignore", quoting=csv.QUOTE_ALL
        )
        writer.writeheader()
        writer.writerows(all_rows)

    logger.info("Merged %d leads into %s", len(all_rows), out.resolve())
    return str(out.resolve())
