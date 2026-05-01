"""Rule-based risk detection for support tickets."""

from __future__ import annotations


HIGH_RISK_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "Potential account compromise or unauthorized access reported.",
        ("unauthorized", "hacked"),
    ),
    (
        "Possible duplicate charge or money deduction issue reported.",
        ("charged twice", "money deducted"),
    ),
    (
        "Suspicious transaction reported.",
        ("suspicious transaction",),
    ),
    (
        "Major service disruption or site accessibility issue reported.",
        ("site is down", "system is down", "outage", "not accessible", "pages are not accessible"),
    ),
]


def assess_risk(text: str) -> dict[str, str]:
    """Classify ticket risk using explicit keyword rules."""
    normalized = text.lower().strip()

    for reason, keywords in HIGH_RISK_RULES:
        for keyword in keywords:
            if keyword in normalized:
                return {"risk": "high", "reason": reason}

    return {"risk": "low", "reason": "No high-risk keywords matched."}
