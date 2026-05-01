"""Basic text preprocessing for support tickets."""

from __future__ import annotations

import re


def clean_text(subject: str | None, issue: str | None) -> str:
    """Combine and lightly normalize ticket text."""
    subject_text = (subject or "").strip()
    issue_text = (issue or "").strip()

    combined = " ".join(part for part in (subject_text, issue_text) if part)
    combined = combined.lower()
    combined = re.sub(r"[\r\n\t]+", " ", combined)
    combined = re.sub(r"[^\w\s./@%-]", " ", combined)
    combined = re.sub(r"\s+", " ", combined)
    return combined.strip()
