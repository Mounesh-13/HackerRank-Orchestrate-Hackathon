"""CSV output writer for support ticket predictions."""

from __future__ import annotations

import csv
from pathlib import Path


OUTPUT_FIELDS = [
    "Issue",
    "Status",
    "Product Area",
    "Response",
    "Justification",
    "Request Type",
]


def write_output(rows: list[dict[str, str]], output_path: str) -> None:
    """Write prediction rows to CSV using the required field order."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()

        for row in rows:
            writer.writerow({field: row.get(field, "") for field in OUTPUT_FIELDS})
